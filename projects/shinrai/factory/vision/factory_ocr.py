"""OCR lane helpers for the Factory Fugu pipeline.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

import httpx

from rescue_log import note_rescue_failure

from factory_kernel.document_context import form_without_drawing_geometry, parse_document_context
from factory_kernel.merge import parse_ocr_dimensions, strip_markup
from factory_kernel.verify import _expected_feature_count, _count_labeled_parts, _SHEET_METAL_KEYWORDS

DEFAULT_INGEST_URL = os.environ.get("FACTORY_INGEST_URL", "http://127.0.0.1:8209")
INGEST_TIMEOUT = float(os.environ.get("FACTORY_INGEST_TIMEOUT", "120"))
UNLIMITED_OCR_URL = os.environ.get(
    "FACTORY_UNLIMITED_OCR_URL", os.environ.get("SHINRAI_UNLIMITED_OCR_URL", "")
).strip().rstrip("/")
UNLIMITED_OCR_TIMEOUT = float(os.environ.get("FACTORY_UNLIMITED_OCR_TIMEOUT", "180"))
QWEN9B_DOC_URL = os.environ.get(
    "FACTORY_QWEN9B_DOC_URL", os.environ.get("SHINRAI_QWEN9B_DOC_URL", "")
).strip().rstrip("/")
QWEN9B_DOC_TIMEOUT = float(os.environ.get("FACTORY_QWEN9B_DOC_TIMEOUT", "300"))
DOC_LANE = os.environ.get("FACTORY_DOC_LANE", "pixelrag").strip().lower()

#: Direct detection-OCR endpoint (OCR_API_SPEC: text + bbox), used as a LAST RESORT when
#: the ingest sidecar comes back with nothing readable.
#:
#: WHY THIS EXISTS. A scanned drawing has no embedded text, so everything downstream
#: depends on OCR. Measured 2026-09-03 on a real customer sheet: the OCR server reads it
#: fine on its own — 30 items including 1150, 551, R576, 475, Ø13, Ø10, 3.2t — while the
#: same page through the ingest sidecar returned SIX CHUNKS AND FIVE CHARACTERS. The
#: sidecar calls the endpoint (200 OK in its access log) and drops the result somewhere
#: inside LiteParse's own client.
#:
#: The pipeline then blocks at `source_pages_unread` before it can even try the doc lane,
#: so a perfectly readable drawing becomes "no entities". Rather than reach into a vendored
#: parser, the factory asks the OCR service itself — the same service, the same contract,
#: one hop shorter. Empty by default: unset it and behaviour is exactly as before.
DIRECT_OCR_URL = os.environ.get(
    "FACTORY_DIRECT_OCR_URL", os.environ.get("SHINRAI_OCR_URL", "")
).strip().rstrip("/")
DIRECT_OCR_LANGUAGE = os.environ.get("FACTORY_DIRECT_OCR_LANGUAGE", "japan").strip()
#: Below this many characters the ingest read is treated as "nothing usable". A drawing
#: whose sidecar read is a handful of whitespace is not a drawing with little text; it is
#: a drawing that was not read.
DIRECT_OCR_MIN_CHARS = int(os.environ.get("FACTORY_DIRECT_OCR_MIN_CHARS", "20"))
#: Quarter turns for the §3.2 sweep — a drawing dimensions its vertical extents with
#: vertical text, and an upright-only pass misses those callouts entirely. Measured on the
#: same sheet: upright found 7 of 11 target dimensions, the sweep found 9 (it recovered
#: 550, 215 and 200, the three vertical ones).
DIRECT_OCR_ORIENTATIONS = os.environ.get("FACTORY_DIRECT_OCR_ORIENTATIONS", "0,90,270").strip()
_PAGE_MARKER = re.compile(r"<PAGE>\s*", re.IGNORECASE)


def ocr_source_path(image_path: Path, vision_images: list[Path] | None) -> Path:
    # Full PDF for OCR (all pages); per-page PNGs are vision-only.
    if image_path.suffix.lower() == ".pdf":
        return image_path
    if vision_images:
        return vision_images[0]
    return image_path


def markdown_page_count(markdown: str) -> int:
    """Count page sections emitted by the document lanes.

    PixelRAG joins pages with markers while Unlimited-OCR may prefix every page
    with one. Both forms must produce the same count before task planning.
    """
    text = (markdown or "").strip()
    if not text:
        return 0
    markers = list(_PAGE_MARKER.finditer(text))
    if not markers:
        return 1
    return len(markers) if markers[0].start() == 0 else len(markers) + 1


async def _unlimited_ocr_one(client: httpx.AsyncClient, path: Path) -> str | None:
    try:
        resp = await client.post(
            f"{UNLIMITED_OCR_URL}/v1/parse",
            params={"filename": path.name},
            files={"file": (path.name, path.read_bytes(), "application/octet-stream")},
        )
        if resp.status_code >= 400:
            return None
        return str(resp.json().get("markdown") or "").strip() or None
    except Exception as exc:  # noqa: BLE001 — a doc lane never costs the job
        note_rescue_failure("unlimited_ocr", f"{UNLIMITED_OCR_URL}/v1/parse", exc)
        return None


def stitch_ocr_pages(parts: list[str | None]) -> str | None:
    """Join per-page markdown under exactly one <PAGE> marker per page."""
    bodies = [_PAGE_MARKER.sub("", part).strip() for part in parts if part and part.strip()]
    bodies = [b for b in bodies if b]
    if not bodies:
        return None
    return "\n".join(f"<PAGE>\n{body}" for body in bodies)


async def unlimited_ocr_markdown(
    image_path: Path,
    *,
    vision_pages: list[Path] | None = None,
) -> str | None:
    """Verbatim Unlimited-OCR markdown for a source document.

    The service reads page images. Handed a PDF it answers 200 with an empty
    markdown rather than an error, so a PDF whose pages this job already
    rendered is read page by page instead of being silently dropped.
    """
    if not UNLIMITED_OCR_URL:
        return None
    async with httpx.AsyncClient(timeout=UNLIMITED_OCR_TIMEOUT) as client:
        md = await _unlimited_ocr_one(client, image_path)
        if md:
            return md
        pages = [page for page in (vision_pages or []) if page != image_path]
        if not pages:
            return None
        return stitch_ocr_pages([await _unlimited_ocr_one(client, page) for page in pages])


async def qwen9b_doc_markdown(image_path: Path, *, vision_pages: list[Path] | None = None) -> str | None:
    """Fast-tier VLM markdown (Qwen3.5-9B). Prefers rendered page PNGs for PDFs."""
    if not QWEN9B_DOC_URL:
        return None
    from doc_vision_markdown import doc_to_markdown

    paths = vision_pages if vision_pages else [image_path]
    base = QWEN9B_DOC_URL if QWEN9B_DOC_URL.endswith("/v1") else f"{QWEN9B_DOC_URL}/v1"
    try:
        return await doc_to_markdown(paths, doc_url=base)
    except Exception as exc:  # noqa: BLE001 — a doc lane never costs the job
        note_rescue_failure("qwen9b_doc", base, exc)
        return None


async def pixelrag_doc_markdown_lane(
    image_path: Path,
    *,
    vision_pages: list[Path] | None = None,
) -> tuple[str | None, str, dict[str, Any]]:
    """PixelRAG lane: Unlimited-OCR baseline + per-page Qwen9B pixel fusion."""
    from pixelrag_doc import pixelrag_doc_markdown

    md, meta = await pixelrag_doc_markdown(image_path, vision_pages=vision_pages)
    if md:
        lane = str(meta.get("lane") or "pixelrag")
        if meta.get("fallback") == "unlimited-ocr-only":
            return md, "unlimited-ocr", meta
        return md, lane, meta
    return None, "", {}


async def hybrid_doc_markdown(
    image_path: Path,
    *,
    vision_pages: list[Path] | None = None,
) -> tuple[str | None, str]:
    """Return (markdown, lane).

    FACTORY_DOC_LANE:
      pixelrag (default) — UOCR baseline + per-page Qwen9B fusion
      qwen9b           — single-call VLM markdown
      unlimited-ocr    — verbatim OCR only
      hybrid           — qwen9b then unlimited-ocr (legacy)
    """
    lane = DOC_LANE
    if lane == "pixelrag":
        md, used, _px_meta = await pixelrag_doc_markdown_lane(image_path, vision_pages=vision_pages)
        if md:
            return md, used
        md = await qwen9b_doc_markdown(image_path, vision_pages=vision_pages)
        if md:
            return md, "qwen9b"
        md = await unlimited_ocr_markdown(image_path, vision_pages=vision_pages)
        if md:
            return md, "unlimited-ocr"
        return None, ""
    if lane == "qwen9b":
        md = await qwen9b_doc_markdown(image_path, vision_pages=vision_pages)
        if md:
            return md, "qwen9b"
        md = await unlimited_ocr_markdown(image_path, vision_pages=vision_pages)
        if md:
            return md, "unlimited-ocr"
        return None, ""
    if lane == "unlimited-ocr":
        md = await unlimited_ocr_markdown(image_path, vision_pages=vision_pages)
        if md:
            return md, "unlimited-ocr"
        return None, ""
    # legacy hybrid
    md = await qwen9b_doc_markdown(image_path, vision_pages=vision_pages)
    if md:
        return md, "qwen9b"
    md = await unlimited_ocr_markdown(image_path, vision_pages=vision_pages)
    if md:
        return md, "unlimited-ocr"
    return None, ""


async def ingest_sketch(
    image_path: Path,
    *,
    tenant_id: str,
    product: str,
    ingest_url: str | None = None,
) -> dict[str, Any]:
    url = (ingest_url or DEFAULT_INGEST_URL).rstrip("/") + "/ingest"
    data = image_path.read_bytes()
    files = {"file": (image_path.name, data, "application/octet-stream")}
    form = {"tenant_id": tenant_id, "product": product}
    async with httpx.AsyncClient(timeout=INGEST_TIMEOUT) as client:
        resp = await client.post(url, data=form, files=files)
        resp.raise_for_status()
        return resp.json()


async def direct_ocr_text(image_path: Path) -> str:
    """Read a page straight from the detection-OCR service. "" on any failure.

    Fail-soft by construction: this is a rescue path, and a rescue that can raise turns a
    degraded job into a failed one. The caller keeps whatever it already had.
    """
    if not DIRECT_OCR_URL:
        return ""
    url = DIRECT_OCR_URL if DIRECT_OCR_URL.endswith("/ocr") else DIRECT_OCR_URL + "/ocr"
    try:
        async with httpx.AsyncClient(timeout=INGEST_TIMEOUT) as client:
            form = {"language": DIRECT_OCR_LANGUAGE}
            if DIRECT_OCR_ORIENTATIONS:
                form["orientations"] = DIRECT_OCR_ORIENTATIONS
            resp = await client.post(
                url,
                data=form,
                files={"file": (image_path.name, image_path.read_bytes(), "application/octet-stream")},
            )
            if resp.status_code >= 400:
                return ""
            items = resp.json().get("results") or []
    except Exception as exc:  # noqa: BLE001 — a rescue never costs the job
        note_rescue_failure("direct_ocr", url, exc)
        return ""
    return "\n".join(str(i.get("text") or "") for i in items if i.get("text"))


async def direct_ocr_items(image_path: Path) -> list[dict[str, Any]]:
    """Every read on a page WITH its box. ``[]`` on any failure.

    ``direct_ocr_text`` keeps only the strings, and that is what the rescue path used —
    so a job rescued by direct OCR reached the pipeline with text and NO positioned
    regions. Without regions `positioned_linears` yields nothing, `bind_plate_extent` has
    no candidates, and the extent falls all the way back to the two largest linears on
    the sheet. Measured 2026-09-06 on normaldrawing_1 in the container: 576 x 551 — the
    R576 and R551 radii — for a part whose own dimension bands say 1150 x 550.
    """
    if not DIRECT_OCR_URL:
        return []
    url = DIRECT_OCR_URL if DIRECT_OCR_URL.endswith("/ocr") else DIRECT_OCR_URL + "/ocr"
    try:
        async with httpx.AsyncClient(timeout=INGEST_TIMEOUT) as client:
            form = {"language": DIRECT_OCR_LANGUAGE}
            if DIRECT_OCR_ORIENTATIONS:
                form["orientations"] = DIRECT_OCR_ORIENTATIONS
            resp = await client.post(
                url,
                data=form,
                files={"file": (image_path.name, image_path.read_bytes(), "application/octet-stream")},
            )
            if resp.status_code >= 400:
                return []
            return list(resp.json().get("results") or [])
    except Exception as exc:  # noqa: BLE001 — a rescue never costs the job
        note_rescue_failure("direct_ocr", url, exc)
        return []


async def ocr_pages_direct_detail(pages: list[Path]) -> tuple[str, list[dict[str, Any]]]:
    """Direct OCR over every page: the joined text AND the positioned regions.

    Regions carry a 1-based ``page`` so a multi-page sheet binds on the right one, and
    boxes in the rendered page's PIXELS — which is what the OCR was handed.
    """
    texts: list[str] = []
    regions: list[dict[str, Any]] = []
    for index, page in enumerate(pages, start=1):
        items = await direct_ocr_items(page)
        if not items:
            continue
        page_text = "\n".join(str(i.get("text") or "") for i in items if i.get("text"))
        if page_text.strip():
            texts.append(page_text)
        for n, item in enumerate(items):
            bbox = item.get("bbox")
            text = str(item.get("text") or "")
            if not text.strip() or not isinstance(bbox, (list, tuple)) or len(bbox) < 4:
                continue
            regions.append({
                "id": f"direct-p{index}-{n}",
                "page": index,
                "bbox": [float(v) for v in bbox[:4]],
                "text": text,
                "confidence": float(item.get("confidence") or item.get("score") or 1.0),
                "source": "direct_ocr",
            })
    return ("\n<PAGE>\n".join(texts)).strip(), regions


async def ocr_pages_direct(pages: list[Path]) -> str:
    """Direct OCR over every page, joined with the page markers the lanes already use."""
    text, _regions = await ocr_pages_direct_detail(pages)
    return text


def enrich_payload_with_regions(
    payload: dict[str, Any], regions: list[dict[str, Any]]
) -> dict[str, Any]:
    """Add positioned regions when the payload has none.

    Never overwrites: a payload that already carries regions came from a lane that
    positioned its own text, and this rescue does not second-guess it.
    """
    if not regions or (payload.get("regions") or []):
        return payload
    out = dict(payload)
    out["regions"] = list(regions)
    out.setdefault("metadata", {})
    if isinstance(out["metadata"], dict):
        out["metadata"]["direct_ocr_regions"] = len(regions)
    return out


def ingest_read_is_empty(payload: dict[str, Any]) -> bool:
    """True when the sidecar returned nothing a pipeline could work from."""
    return len(ocr_text_from_ingest(payload).strip()) < DIRECT_OCR_MIN_CHARS


def enrich_payload_with_doc_md(payload: dict[str, Any], markdown: str, lane: str) -> dict[str, Any]:
    out = dict(payload)
    chunks = list(out.get("chunks") or [])
    chunks.insert(
        0,
        {
            "text": markdown,
            "page_start": 1,
            "page_end": max(1, markdown_page_count(markdown)),
            "source": lane,
        },
    )
    out["chunks"] = chunks
    out.setdefault("metadata", {})
    if isinstance(out["metadata"], dict):
        out["metadata"]["doc_markdown_lane"] = lane
        if lane == "unlimited-ocr":
            out["metadata"]["unlimited_ocr"] = True
        elif lane == "qwen9b":
            out["metadata"]["qwen9b_doc"] = True
        elif lane == "pixelrag":
            out["metadata"]["pixelrag_doc"] = True
    return out


def enrich_payload_with_uocr(payload: dict[str, Any], markdown: str) -> dict[str, Any]:
    return enrich_payload_with_doc_md(payload, markdown, "unlimited-ocr")


def ocr_text_from_ingest(ingest_payload: dict[str, Any]) -> str:
    chunks = ingest_payload.get("chunks") or []
    parts: list[str] = []
    for c in chunks:
        parts.append(str(c.get("content") or c.get("text") or ""))
    return "\n".join(parts)


def order_form_clarify_stub(
    ingest_payload: dict[str, Any],
    *,
    source_path: str = "",
) -> dict[str, Any]:
    """Honest clarify when the upload is a form/cover sheet without drawable geometry."""
    text = ocr_text_from_ingest(ingest_payload)
    ctx = parse_document_context(text, source_path=source_path)
    meta = ctx.to_metadata()
    meta["form_only"] = True
    if ctx.spec_context():
        meta["document_context_text"] = ctx.spec_context()
    return {
        "units": "mm",
        "view": "unknown",
        "entities": [],
        "features": [],
        "clarify": [
            {
                "code": "form_only_no_drawing",
                "message_en": (
                    "This upload looks like a quote or order form without dimensioned geometry. "
                    "Attach a technical drawing PDF or scan with labeled dimensions."
                ),
                "message_ja": (
                    "見積・発注フォームのみで寸法付き図面が見つかりません。"
                    "寸法のある技術図面PDFまたはスキャンを添付してください。"
                ),
            }
        ],
        "metadata": meta,
    }


def attach_document_context(
    ir_dict: dict[str, Any],
    ingest_payload: dict[str, Any],
    *,
    source_path: str = "",
) -> dict[str, Any]:
    ocr_text = ocr_text_from_ingest(ingest_payload)
    if not ocr_text.strip():
        return ir_dict
    ctx = parse_document_context(ocr_text, source_path=source_path)
    ir_dict.setdefault("metadata", {})
    if isinstance(ir_dict["metadata"], dict):
        ir_dict["metadata"].update(ctx.to_metadata())
        spec = ctx.spec_context()
        if spec:
            ir_dict["metadata"]["document_context_text"] = spec
    return ir_dict


# A plate edge is a bare number. A number welded to a letter is a material grade
# or a drawing number (SUS304, SPHC, Ａ0770), and a number behind ø/φ/の/R is a
# diameter callout — none of those are outline dimensions. Reading "SUS304" as a
# 304 mm edge is how a Ø100 flange became a 304×261 plate.
_BARE_NUM = re.compile(
    r"(?<![\d.\-A-Za-zＡ-Ｚａ-ｚ°øØΦφのR])(\d{2,4}(?:\.\d+)?)(?![\d.])"
)
_NOISE_LINE = re.compile(
    r"(年|月|日|時|分|TEL|FAX|No\.?|〒|\d{3}-\d{4}|数量|個|枚|見積|注文|株式会社|有限会社)",
    re.IGNORECASE,
)
_PLATE_LINEAR_MAX = 800.0
_PLATE_LINEAR_MIN = 10.0
# Above this a printed diameter is the part outline, below it a hole.
_OUTLINE_DIAMETER_MIN = 50.0
_SLOT_KEYWORDS = re.compile(r"長穴|スロット|slot|cutout|開口|抜き|window", re.IGNORECASE)


def harvest_plate_dims(text: str) -> list[float]:
    vals: set[float] = set()
    for line in strip_markup(text).splitlines():
        if _NOISE_LINE.search(line):
            continue
        for m in _BARE_NUM.finditer(line):
            try:
                v = float(m.group(1))
            except ValueError:
                continue
            if _PLATE_LINEAR_MIN <= v <= _PLATE_LINEAR_MAX:
                vals.add(v)
    return sorted(vals, reverse=True)


def _plausible_plate_pair(linears: list[float], harvested: list[float]) -> tuple[float, float] | None:
    """Pick the best two plate edges — prefer labeled OCR linears over bare-number harvest."""
    labeled = sorted(
        {v for v in linears if _PLATE_LINEAR_MIN <= v <= _PLATE_LINEAR_MAX},
        reverse=True,
    )
    if len(labeled) >= 2:
        return labeled[0], labeled[1]
    pool = sorted(
        {v for v in (labeled + harvested) if _PLATE_LINEAR_MIN <= v <= _PLATE_LINEAR_MAX},
        reverse=True,
    )
    if len(pool) >= 2:
        return pool[0], pool[1]
    return None


def stamp_complexity_clarify(ir: dict[str, Any], text: str) -> dict[str, Any]:
    expected = _expected_feature_count(text)
    produced = len(ir.get("features") or []) + sum(
        1 for e in ir.get("entities") or [] if e.get("kind") == "circle"
    )
    if expected >= 2 and produced + 1 < expected:
        clarify = list(ir.get("clarify") or [])
        if not any(isinstance(c, dict) and c.get("code") == "complex_drawing" for c in clarify):
            clarify.append(
                {
                    "code": "complex_drawing",
                    "message_en": (
                        f"Drawing calls out ~{expected} holes/features but automatic reading "
                        f"produced only {produced}. Review and complete the geometry before generating."
                    ),
                    "message_ja": (
                        f"図面には約{expected}個の穴/特徴の指示がありますが、自動読取では{produced}個"
                        "のみでした。生成前に形状を確認・補完してください。"
                    ),
                }
            )
        ir["clarify"] = clarify
    return ir


def stamp_drawing_complexity(ir: dict[str, Any], text: str) -> dict[str, Any]:
    """Stamp hard clarify codes when OCR signals exceed flat-plate kernel capability."""
    ir = stamp_complexity_clarify(ir, text)
    clarify = list(ir.get("clarify") or [])
    codes = {c.get("code") for c in clarify if isinstance(c, dict)}

    entities = ir.get("entities") or []
    ops = ir.get("ops") or []
    has_polygon = any(isinstance(e, dict) and e.get("kind") == "polygon" for e in entities)
    has_bend = any(isinstance(op, dict) and op.get("kind") == "sheet_bend" for op in ops)
    is_flat = (
        not has_polygon
        and not has_bend
        and not any(isinstance(op, dict) and op.get("kind") == "revolve" for op in ops)
    )

    if _SHEET_METAL_KEYWORDS.search(text or "") and is_flat and "bend_geometry" not in codes:
        clarify.append(
            {
                "code": "bend_geometry",
                "message_en": (
                    "Sheet-metal bends or formed geometry detected in the drawing. "
                    "Automatic flat-plate CAD cannot represent this part yet — review required."
                ),
                "message_ja": (
                    "図面に曲げ/板金/成形の指示があります。"
                    "自動平板CADではこの部品を表現できません — 確認が必要です。"
                ),
            }
        )
    elif has_bend or has_polygon:
        # Formed solid already present — strip stale bend_geometry from earlier flat pass.
        clarify = [c for c in clarify if not (isinstance(c, dict) and c.get("code") == "bend_geometry")]
        codes = {c.get("code") for c in clarify if isinstance(c, dict)}

    if _count_labeled_parts(text or "") >= 2 and len(entities) <= 1 and "multi_part_drawing" not in codes:
        clarify.append(
            {
                "code": "multi_part_drawing",
                "message_en": (
                    "Multiple numbered parts appear on this sheet. "
                    "Choose which part to model before generating CAD."
                ),
                "message_ja": (
                    "この図面には複数の部品番号があります。"
                    "CAD生成前に対象部品を選んでください。"
                ),
            }
        )

    cutouts = [f for f in (ir.get("features") or []) if isinstance(f, dict) and f.get("kind") == "rect_cutout"]
    if _SLOT_KEYWORDS.search(text or "") and not cutouts and "complex_drawing" not in codes:
        clarify.append(
            {
                "code": "complex_drawing",
                "message_en": (
                    "Drawing shows rectangular slots/cutouts. Confirm cutout positions and sizes before generating."
                ),
                "message_ja": (
                    "図面に角穴/スロット/開口があります。生成前に位置と寸法を確認してください。"
                ),
            }
        )

    ir["clarify"] = clarify
    return ir


def _degraded_clarify() -> dict[str, str]:
    return {
        "code": "vision_degraded",
        "message_en": "Automatic vision failed — geometry was inferred from OCR only. Review every dimension before generating.",
        "message_ja": "ビジョン読取に失敗したため、OCRのみから形状を推定しました。生成前に全寸法を確認してください。",
    }


def _fallback_disk_ir(
    text: str,
    dims: list[Any],
    *,
    units: str,
    thicknesses: list[float],
) -> dict[str, Any] | None:
    """OCR-only outline for a disk/flange drawing — a circle, never a rectangle.

    The plate reconstruction below picks the two largest bare numbers as edges,
    which on a round part turns a material grade and OCR noise into a rectangle.
    A drawing the classifier reads as a flange gets its outline from the largest
    printed diameter instead, and stays degraded so review still owns it.
    """
    outline = sorted(
        {d.value for d in dims if d.kind == "diameter" and d.value > _OUTLINE_DIAMETER_MIN},
        reverse=True,
    )
    if not outline:
        # No printed diameter big enough to be an outline — say so rather than
        # inventing a shape. The caller falls through to the clarify stub.
        return None
    outer = outline[0]
    ir: dict[str, Any] = {
        "units": units,
        "view": "front",
        "entities": [{"kind": "circle", "id": "disk", "center": [0, 0], "diameter": outer}],
        "dimensions": [{"type": "diameter", "id": "ocr_od", "value": outer, "target": "disk",
                        "source": "ocr_callout"}],
        "features": [],
        "ops": [],
        "metadata": {
            "ocr_text": text[:4000],
            "vision_degraded": True,
            "fugu": True,
            "part_family": "disk",
            "ocr_outline_source": "ocr_diameter",
        },
        "clarify": [_degraded_clarify()],
    }
    if thicknesses:
        ir["ops"].append({"kind": "extrude", "profile": "disk", "height": thicknesses[0]})
    return stamp_drawing_complexity(ir, text)


def fallback_ir_from_ocr(ingest_payload: dict[str, Any]) -> dict[str, Any] | None:
    text = ocr_text_from_ingest(ingest_payload)
    dims = parse_ocr_dimensions(text)
    if not dims and not harvest_plate_dims(text):
        return None
    units = "in" if sum(1 for d in dims if d.unit == "in") > sum(1 for d in dims if d.unit == "mm") else "mm"
    diameters = sorted(
        {d.value for d in dims if d.kind == "diameter" and 0.8 <= d.value <= 50.0}
    )
    linears = sorted({d.value for d in dims if d.kind == "linear"}, reverse=True)
    thicknesses = [d.value for d in dims if d.kind == "thickness" and 0.1 <= d.value <= 100.0]

    from engineering_parser.part_family import PartFamily, classify_part_family

    if classify_part_family(text) is PartFamily.DISK:
        return _fallback_disk_ir(text, dims, units=units, thicknesses=thicknesses)

    harvested = harvest_plate_dims(text)
    pair = _plausible_plate_pair(linears, harvested)
    if pair is None:
        return None
    width, height = pair
    ir: dict[str, Any] = {
        "units": units,
        "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": width, "height": height}],
        "dimensions": [
            # `_plausible_plate_pair` picks the two largest plausible linears — an
            # assumption about WHICH numbers are the outline, so: extent_guess.
            {"type": "linear", "id": "ocr_w", "value": width, "target": "plate.w",
             "source": "extent_guess"},
            {"type": "linear", "id": "ocr_h", "value": height, "target": "plate.h",
             "source": "extent_guess"},
        ],
        "features": [],
        "ops": [],
        "metadata": {"ocr_text": text[:4000], "vision_degraded": True, "fugu": True},
    }
    if diameters:
        ir["features"].append(
            {
                "kind": "hole",
                "id": "h1",
                "center": [width / 2, height / 2],
                "diameter": diameters[0],
                # Dead centre because nothing located it, and the smallest printed
                # diameter because nothing said which hole this is. Measured 2026-09-07
                # on normaldrawing_1: (575, 275) on an 1150 x 550 plate whose real holes
                # are four phi-13 and two phi-10 elsewhere. Stamped so it cannot be read
                # downstream as a position off the drawing.
                "position_source": "midline_default",
            }
        )
    if thicknesses:
        ir["ops"].append({"kind": "extrude", "profile": "plate", "height": thicknesses[0]})
    ir.setdefault("clarify", []).append(_degraded_clarify())
    return stamp_drawing_complexity(ir, text)


def fallback_clarify_stub(ingest_payload: dict[str, Any], vision_errors: list[str]) -> dict[str, Any] | None:
    text = ocr_text_from_ingest(ingest_payload)
    if not text.strip():
        return None
    ir = fallback_ir_from_ocr(ingest_payload)
    if ir is None:
        return None
    ir.setdefault("metadata", {})
    if isinstance(ir["metadata"], dict):
        ir["metadata"]["vision_errors"] = vision_errors[:3]
    return ir
