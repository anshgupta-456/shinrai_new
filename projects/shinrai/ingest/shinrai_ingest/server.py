"""The doc-ingest sidecar, assembled (INGEST-PLAN step 8). FastAPI :8209.

POST /ingest (multipart ``file`` + ``tenant_id`` + ``product``, fail-closed)
→ {source_kind, chunks[].{index,content,char_start,char_end,page_start,
page_end}, tables[], regions[], assets[]} — byte-compatible + ADDITIVE only.

The sidecar NEVER embeds, NEVER writes the brain, NEVER egresses (D1) —
Node owns bge-m3 + ns-gated brain writes. tenant/product here is
defense-in-depth ONLY (Node owns the namespace) but still default-DENY.
All sync engine work runs in a threadpool so /health never wedges (C3).
"""
from __future__ import annotations

import logging
import os
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, Response

from shinrai_ingest.adapters.odl_tables import OdlTableParser, append_table_sections
from shinrai_ingest.adapters.unlimited_ocr import markdown_to_page_segments
from shinrai_ingest.chunk_meta import annotate_chunks
from shinrai_ingest.chunk_size import choose_chunk_size, overlap_for
from shinrai_ingest.chunker import chunk_parsed, chunk_sections
from shinrai_ingest.document_ir import build_document_ir
from shinrai_ingest.guards import (
    GuardRejection,
    check_forbidden_extension,
    check_upload_size,
    check_zip_bomb,
    require_ns,
)
from shinrai_ingest.headings import detect_headings
from shinrai_ingest.identity import extract_identity
from shinrai_ingest.quality import build_quality_report, stamp_ocr_confidence
from shinrai_ingest.interfaces import LayoutParser, NoLayout, TextParser
from shinrai_ingest.parse_pool import ProcessParser, parse_workers
from shinrai_ingest.parser_router import ParserRouter
from shinrai_ingest.sections import assign_sections, build_sections
from shinrai_ingest.table_rows import expand_table_row_chunks
from shinrai_ingest.types import ParsedDocument, Section
from shinrai_ingest.unlock import WrongPassword, unlock_pdf

logger = logging.getLogger("shinrai-ingest")

# /render uses pypdfium2 in this process's threads; PDFium is not thread-safe, so one render at a time (parsing runs in worker processes).
_PDFIUM_LOCK = threading.Lock()


def _int_env(name: str, default: int, lo: int, hi: int) -> int:
    """Read a clamped integer env override. Invalid/empty → default; the result
    is bounded to [lo, hi] so a bad value can never produce degenerate chunking."""
    try:
        v = int(os.environ.get(name, "").strip() or default)
    except (ValueError, AttributeError):
        v = default
    return max(lo, min(hi, v))


# Product default is the original ingest size: 1000 chars, overlap 200.
# Stage 5.3 tabular-450 / transcript-1500 routing is opt-in
# (SHINRAI_INGEST_CHUNK_ROUTER=1). SHINRAI_INGEST_CHUNK_MAX_CHARS still wins
# globally. OVERLAP is capped at half the chosen chunk.
MAX_CHARS = _int_env("SHINRAI_INGEST_CHUNK_MAX_CHARS", 1000, 120, 4000)
OVERLAP = _int_env("SHINRAI_INGEST_CHUNK_OVERLAP", 200, 0, MAX_CHARS // 2)
# Heuristic headings for PDF/OCR/txt (audit B2b). Default ON: a miss is today's
# empty-sections behavior; set SHINRAI_INGEST_HEURISTIC_HEADINGS=0 to disable.
HEURISTIC_HEADINGS = os.environ.get("SHINRAI_INGEST_HEURISTIC_HEADINGS", "1") != "0"


def _chunk_params(
    text: str, filename: str = "", source_kind: str = ""
) -> tuple[int, int, str, float]:
    """Per-doc max_chars + overlap. Explicit env override still wins."""
    max_chars, profile, ratio = choose_chunk_size(text, filename, source_kind)
    return max_chars, overlap_for(max_chars, OVERLAP), profile, ratio


def _sections_for(parsed: ParsedDocument) -> list[Section]:
    """Native parser sections win; otherwise a conservative line sniff."""
    if parsed.sections:
        return list(parsed.sections)
    if not HEURISTIC_HEADINGS:
        return []
    markers = detect_headings(parsed.text, parsed.segments)
    if not markers:
        return []
    return build_sections(markers, len(parsed.text), parsed.segments)


def _chunk_dict(c) -> dict:
    row = {
        "index": c.index,
        "content": c.content,
        "primary_content": c.primary_content,
        "char_start": c.char_start,
        "char_end": c.char_end,
        "page_start": c.page_start,
        "page_end": c.page_end,
        "section_id": c.section_id,
        "section_path": c.section_path,
    }
    if c.meta:
        row["meta"] = c.meta
    return row


def _layout_parser_from_env() -> LayoutParser:
    mode = os.environ.get("SHINRAI_LAYOUT_MODE", "off").strip().lower()
    if mode == "odl":
        return OdlTableParser()
    if mode not in {"off", ""}:
        # unknown mode: fail CLOSED to the safe default, loudly
        logger.warning("unknown SHINRAI_LAYOUT_MODE=%r — tables lane OFF", mode)
    return NoLayout()


def build_app(
    text_parser: TextParser | None = None,
    layout_parser: LayoutParser | None = None,
) -> FastAPI:
    """Engines are injected (D7); production wiring comes from env.

    ``text_parser`` defaults to the native document ``ParserRouter`` (docx/xlsx/
    csv/md → native parsers; pdf/images/pptx/plain-text/unknown → LiteParse
    verbatim). The router IS a TextParser, so an injected parser (tests, the
    slow-parse wedge fixture) still works exactly as before.
    """
    # Documents are parsed in worker PROCESSES by default (parse_pool.py): PDFium is not thread-safe and three documents parsed in threads
    # at once crashed the whole sidecar. An injected parser (tests) and SHINRAI_INGEST_PARSE_WORKERS=0 keep the in-process behaviour.
    if text_parser is None:
        text_parser = ProcessParser() if parse_workers() > 0 else ParserRouter()
    layout_parser = layout_parser or _layout_parser_from_env()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        warm = getattr(text_parser, "warm", None)
        if warm is not None:  # start the parse workers now: importing the parsers takes seconds a first document should not wait for
            try:
                await run_in_threadpool(warm)
            except Exception:  # noqa: BLE001
                logger.exception("parse workers did not warm up; they start on the first document")
        yield

    app = FastAPI(title="shinrai-ingest", version="0.1.0", lifespan=lifespan)

    @app.exception_handler(GuardRejection)
    async def guard_handler(request: Request, exc: GuardRejection):
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": {"en": exc.detail_en, "ja": exc.detail_ja}},
        )

    @app.exception_handler(Exception)
    async def uncaught_handler(request: Request, exc: Exception):
        # Never leak raw 500 with HTML traceback to the caller.
        # Log for operator; return structured error so the BE can surface a
        # useful message ("ingest 502: ...") instead of opaque "Internal Server Error".
        logger.exception("unhandled error in /ingest (or other): %s", exc)
        return JSONResponse(
            status_code=500,
            content={"error": {"en": "internal ingest error", "ja": "内部エラー"}},
        )

    @app.post("/unlock")
    async def unlock(request: Request):
        """A password-protected PDF + the owner's password → an UNLOCKED COPY of the PDF (unlock.py). The caller then runs it through
        the normal reading job, so every lane (text, tables, OCR, page render) reads an ordinary PDF. The password is used in this
        call only: never logged, never stored, never in an error. A PDF that is not locked comes back unchanged."""
        form = await request.form()

        def field(name: str):
            vals = form.getlist(name)
            return vals[0] if len(vals) == 1 else (vals or None)

        require_ns(field("tenant_id"), field("product"))
        upload = field("file")
        if upload is None or isinstance(upload, (str, list)):
            raise GuardRejection(422, "file is required", "file は必須です")
        filename = upload.filename or "upload.pdf"
        if not filename.lower().endswith(".pdf"):
            raise GuardRejection(422, "only a PDF can be unlocked", "PDF のみロック解除できます")
        password = field("password")
        if not isinstance(password, str) or not password:
            raise GuardRejection(422, "password is required", "password は必須です")
        data = await upload.read()
        check_upload_size(data)

        def unlock_locked():
            with _PDFIUM_LOCK:
                return unlock_pdf(data, password)

        try:
            out = await run_in_threadpool(unlock_locked)
        except WrongPassword:
            raise GuardRejection(422, "the password is incorrect for this PDF", "このPDFのパスワードが正しくありません") from None
        return Response(
            content=out,
            media_type="application/pdf",
            headers={"X-Was-Locked": "0" if out is data else "1", "Cache-Control": "no-store"},
        )

    @app.post("/ingest")
    async def ingest(request: Request):
        form = await request.form()

        # duplicate-field smuggling → the raw LIST reaches require_ns → 422
        def field(name: str):
            vals = form.getlist(name)
            return vals[0] if len(vals) == 1 else (vals or None)

        tenant_id, product = require_ns(field("tenant_id"), field("product"))

        upload = field("file")
        if upload is None or isinstance(upload, (str, list)):
            raise GuardRejection(422, "file is required", "file は必須です")
        filename = upload.filename or "upload.bin"
        data = await upload.read()

        check_upload_size(data)
        check_forbidden_extension(filename)
        check_zip_bomb(data)

        parsed: ParsedDocument = await run_in_threadpool(text_parser.parse, data, filename)

        tables = parsed.tables
        if filename.lower().endswith(".pdf"):
            lane_tables = await run_in_threadpool(layout_parser.extract_tables, data)
            if lane_tables:
                tables = lane_tables

        text = append_table_sections(parsed.text, tables)
        # Structure-aware chunking (Stage 3): chunk WITHIN heading sections when
        # present (never across a heading, never split a table), else delegate
        # to chunk_parsed VERBATIM. Section char-ranges are in parsed.text
        # space; append_table_sections only APPENDS, so the (section-less)
        # PDF/OCR lane is byte-for-byte unchanged when the sniff finds nothing.
        # Per-doc max_chars: default 1000/200; router is opt-in.
        sections = _sections_for(parsed)
        max_chars, overlap, profile, ratio = _chunk_params(
            text, filename, parsed.source_kind
        )
        extra_bounds = None
        if profile == "tabular":
            extra_bounds = [
                s.char_start
                for s in parsed.segments
                if s.kind == "page" and s.char_start > 0
            ]
        chunks = chunk_sections(
            ParsedDocument(text=text, segments=parsed.segments, sections=sections),
            max_chars=max_chars,
            overlap=overlap,
            extra_bounds=extra_bounds,
        )
        # Tag chunks with their deterministic heading section (Stage 2). Now
        # EXACT: no chunk crosses a heading, so the by-start tag is unambiguous.
        # No-op when the format has no headings (section_id stays None).
        assign_sections(chunks, sections)
        chunks = expand_table_row_chunks(chunks)
        identity = extract_identity(parsed.text, filename, parsed.segments)
        chunks = annotate_chunks(
            chunks,
            identity,
            source_kind=parsed.source_kind,
            ocr_used=parsed.ocr_used,
            page_segments=parsed.segments,
            text=parsed.text,
        )
        quality = build_quality_report(
            ocr_used=parsed.ocr_used,
            page_count=parsed.page_count,
            parser_meta=parsed.parser_meta,
            chunks=chunks,
            tables=tables,
            page_segments=parsed.segments,
            text=text,
        )
        stamp_ocr_confidence(chunks, quality, parser_meta=parsed.parser_meta)
        document_ir = build_document_ir(
            ParsedDocument(
                text=text,
                segments=parsed.segments,
                sections=sections,
                tables=tables,
                page_count=parsed.page_count,
                source_kind=parsed.source_kind,
                ocr_used=parsed.ocr_used,
            ),
            identity=identity,
            profile=profile,
            tables=tables,
        )

        logger.info(
            "ingest ok tenant=%s product=%s kind=%s pages=%s chunks=%d tables=%d regions=%d sections=%d",
            tenant_id, product, parsed.source_kind, parsed.page_count,
            len(chunks), len(tables), len(parsed.layout_regions), len(sections),
        )
        # FROZEN: source_kind + chunks[].{index,content}. Everything else is
        # additive — new data means NEW keys, never reshaped ones (Mutant F).
        # section_id/section_path (per chunk) + sections[] are Stage-2 additions.
        # identity is Stage-4: document card, never injected into chunk content.
        return {
            "source_kind": parsed.source_kind,
            "page_count": parsed.page_count,
            "ocr_used": parsed.ocr_used,
            "chunks": [_chunk_dict(c) for c in chunks],
            "tables": [t.to_dict() for t in tables],
            "regions": [r.to_dict() for r in parsed.layout_regions],
            "assets": [a.to_dict() for a in parsed.assets],
            "sections": [s.to_dict() for s in sections],
            "parser_meta": {
                **(parsed.parser_meta or {}),
                "table_char_ratio": round(ratio, 4),
                "chunk_profile": profile,
                "chunk_max_chars": max_chars,
            },
            "identity": identity,
            "quality": quality,
            "document_ir": document_ir,
        }

    @app.post("/render")
    async def render(request: Request):
        """One page → PNG for the FE bbox TRUST overlay (multipart file+page).

        No ns fields: the BE only ever sends bytes it already authorized from
        its own blob store, and nothing here persists or egresses.
        """
        from fastapi import Response

        from shinrai_ingest.render import render_page

        form = await request.form()
        upload = form.get("file")
        if upload is None or isinstance(upload, str):
            raise GuardRejection(422, "file is required", "file は必須です")
        filename = upload.filename or "upload.bin"
        data = await upload.read()
        check_upload_size(data)
        check_forbidden_extension(filename)
        try:
            page = int(str(form.get("page") or "1"))
        except ValueError:
            raise GuardRejection(422, "bad page", "page が不正です") from None
        try:
            dpi = int(str(form.get("dpi") or "150"))
        except ValueError:
            raise GuardRejection(422, "bad dpi", "dpi が不正です") from None
        try:
            max_edge = int(str(form.get("max_edge") or "0"))
        except ValueError:
            raise GuardRejection(422, "bad max_edge", "max_edge が不正です") from None
        fmt = str(form.get("format") or "png").strip().lower()
        if fmt in ("jpg", "jpeg"):
            fmt = "jpeg"
        else:
            fmt = "png"
        try:
            quality = int(str(form.get("quality") or "60"))
        except ValueError:
            raise GuardRejection(422, "bad quality", "quality が不正です") from None
        def render_locked():
            with _PDFIUM_LOCK:
                return render_page(data, filename, page, dpi, max_edge=max_edge, fmt=fmt, quality=quality)

        png, w_pt, h_pt, count = await run_in_threadpool(render_locked)
        return Response(
            content=png,
            media_type="image/jpeg" if fmt == "jpeg" else "image/png",
            headers={
                "X-Page-Width-Pts": f"{w_pt:.2f}",
                "X-Page-Height-Pts": f"{h_pt:.2f}",
                "X-Page-Count": str(count),
            },
        )

    @app.post("/preview")
    async def preview(request: Request):
        """ORIGINAL-file preview: office/text bytes → structured blocks
        (paragraphs + REAL tables), the faithful "original" view alongside
        the extracted-text path. Multipart ``file`` like /render.

        No ns fields: the BE only ever sends bytes it already authorized from
        its own blob store, and nothing here persists or egresses. Office/text
        family → blocks; anything else (pdf/images/binary) → unsupported, [].
        """
        from shinrai_ingest.office_preview import generate_preview

        form = await request.form()
        upload = form.get("file")
        if upload is None or isinstance(upload, str):
            raise GuardRejection(422, "file is required", "file は必須です")
        filename = upload.filename or "upload.bin"
        data = await upload.read()
        check_upload_size(data)
        # An office file is a zip: the same bomb guard as /ingest, before anything unpacks it.
        check_zip_bomb(data)
        preview_kind, blocks = await run_in_threadpool(
            generate_preview, data, filename
        )
        return {"ok": True, "preview_kind": preview_kind, "blocks": blocks}

    @app.post("/convert-pdf")
    async def convert_pdf(request: Request):
        """Office bytes -> PDF bytes, so Files can show a .pptx as it really is.

        Conversion ONLY: nothing is parsed, chunked, embedded or persisted here,
        and citation geometry still comes from the normal ingest lane. Same
        no-ns contract as /render — the BE only sends bytes it already
        authorized from its own blob store.
        """
        from fastapi import Response

        from shinrai_ingest.office_pdf import (
            OfficeConvertError,
            convert_to_pdf,
            is_convertible,
        )

        form = await request.form()
        upload = form.get("file")
        if upload is None or isinstance(upload, str):
            raise GuardRejection(422, "file is required", "file は必須です")
        filename = upload.filename or "upload.bin"
        data = await upload.read()
        check_upload_size(data)
        check_forbidden_extension(filename)
        # Same bomb guard as /ingest: LibreOffice would otherwise unpack a hostile zip with no limit.
        check_zip_bomb(data)
        if not is_convertible(filename):
            raise GuardRejection(
                415,
                "not a convertible office document",
                "変換できない形式です",
            )
        try:
            pdf = await run_in_threadpool(convert_to_pdf, data, filename)
        except OfficeConvertError as exc:
            # Honest 503: the caller falls back to the reconstructed preview
            # rather than showing a broken viewer.
            logger.warning("office->pdf failed for %s: %s", filename[:80], exc)
            raise GuardRejection(
                503,
                f"conversion unavailable: {exc}",
                "変換サービスを利用できません",
            ) from None
        return Response(content=pdf, media_type="application/pdf")

    @app.get("/health")
    def health():
        # trivial by design — never awaits parsing (C3); the wedge test holds this
        return {"status": "healthy", "service": "shinrai-ingest"}

    @app.post("/chunk-markdown")
    async def chunk_markdown(request: Request):
        """Chunk Unlimited-OCR structured markdown into page-spanned chunks.

        PURE text processing — no file I/O, no egress, no engine calls (D1 holds).
        The BE calls this after fetching markdown from the on-prem Unlimited-OCR
        MCP; the deterministic /ingest run (separately) supplies the bboxes. Body:
        ``{"markdown": "<PAGE>...\\n<PAGE>..."}`` → ``{chunks: [{index, content,
        char_start, char_end, page_start, page_end}]}``.
        """
        payload = await request.json()
        md = (payload or {}).get("markdown") or ""
        if not isinstance(md, str) or not md.strip():
            return {"chunks": []}
        text, segs = markdown_to_page_segments(md)
        parsed_md = ParsedDocument(text=text, segments=segs)
        sections = _sections_for(parsed_md)
        filename = payload.get("filename") if isinstance(payload, dict) else ""
        fname = filename if isinstance(filename, str) else "upload.md"
        max_chars, overlap, _profile, _ratio = _chunk_params(text, fname, "text")
        if sections:
            chunks = chunk_sections(
                ParsedDocument(text=text, segments=segs, sections=sections),
                max_chars=max_chars,
                overlap=overlap,
            )
            assign_sections(chunks, sections)
        else:
            chunks = chunk_parsed(
                parsed_md,
                max_chars=max_chars,
                overlap=overlap,
            )
        chunks = expand_table_row_chunks(chunks)
        identity = extract_identity(
            text,
            fname,
            segs,
        )
        chunks = annotate_chunks(
            chunks,
            identity,
            source_kind="text",
            page_segments=segs,
            text=text,
        )
        quality = build_quality_report(
            ocr_used=False,
            page_count=len(segs) or None,
            chunks=chunks,
            page_segments=segs,
            text=text,
        )
        stamp_ocr_confidence(chunks, quality)
        return {
            "identity": identity,
            "quality": quality,
            "chunks": [_chunk_dict(c) for c in chunks],
        }

    return app


app = build_app() if os.environ.get("SHINRAI_INGEST_AUTOBUILD", "1") == "1" else None
