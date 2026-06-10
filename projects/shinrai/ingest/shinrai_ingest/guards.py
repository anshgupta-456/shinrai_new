"""Fail-closed edge guards (INGEST-PLAN step 4).

Direction law (binding): ns / size / bomb / pixel-cap / forbidden-format =
FAIL-CLOSED (reject the request). Tables lane / per-page OCR / asset crops =
FAIL-SOFT (degrade, keep text ingest). Inverting either direction is a bug
(Mutants A/E).

Lifts: 20MB / 200MB / 5000-member / 5000-page caps + NUL scrub from
internal-rag parsers.py @ 8b90cc7. THE HIGH FIX (the open finding from the
pre-wipe review, now CLOSED here): a per-page pixel budget on EVERY
rasterization + an explicit PIL.Image.MAX_IMAGE_PIXELS.
"""
from __future__ import annotations

import io
import zipfile

import PIL.Image

# ── constants (module-level so tests/mutants can see them) ──────────────────
MAX_UPLOAD_BYTES = 20 * 1024 * 1024  # 413 beyond this
MAX_DECOMPRESSED_BYTES = 200 * 1024 * 1024  # zip pre-expand inspection
MAX_ZIP_MEMBERS = 5000
MAX_PAGES = 5000
MAX_DPI = 300.0
# ~50 MPix/page: a 2000x2000pt MediaBox at dpi 300 (≈69 MPix) is rejected.
PIXEL_BUDGET_PER_PAGE = 50_000_000

VALID_PRODUCTS = frozenset({"corporate", "education"})
MAX_TENANT_LEN = 256

# Vector formats LiteParse would hand to Ghostscript-class delegates — banned
# upstream of any engine (415, permanent — DECISIONS #2).
FORBIDDEN_EXTENSIONS = frozenset({"svg", "eps", "ps", "ai"})

# Office + raster-image formats: the LibreOffice/ImageMagick→PDF funnel needs
# libgs10 (AGPL), so it is NOT in the image — these are DEFERRED to an
# AGPL-free converter (415 with a deferral message, distinct from forbidden).
# The TRUST-spine path (PDF) and plain text are unaffected.
DEFERRED_EXTENSIONS = frozenset(
    {"docx", "xlsx", "pptx", "doc", "xls", "ppt", "png", "jpg", "jpeg", "gif", "bmp", "tiff", "tif", "webp"}
)

# THE HIGH FIX, part 2: a hard ceiling for any PIL decode in this process.
# (PIL's default is ~178 MPix with only a warning below 2x; we make it a
# hard, lower ceiling.)
PIL.Image.MAX_IMAGE_PIXELS = PIXEL_BUDGET_PER_PAGE


class GuardRejection(Exception):
    """Fail-closed rejection. server.py maps this 1:1 onto an HTTP error."""

    def __init__(self, status_code: int, detail_en: str, detail_ja: str):
        self.status_code = status_code
        self.detail_en = detail_en
        self.detail_ja = detail_ja
        super().__init__(f"{status_code}: {detail_en}")


# ── ns guard (defense-in-depth — Node owns the namespace; default-DENY) ─────
def require_ns(tenant_id: object, product: object) -> tuple[str, str]:
    """Mirror of BE product.ts: exact strings only, anything else → 422.
    Duplicate/array form fields arrive as lists from multipart parsers —
    they are NOT str and are rejected (smuggling guard)."""
    if not isinstance(tenant_id, str) or not tenant_id.strip():
        raise GuardRejection(422, "tenant_id is required", "tenant_id は必須です")
    # reject ALL C0/C1 control chars + DEL (not just CR/LF/NUL) — these reach
    # the sidecar's stdout logs, so anything below 0x20 / 0x7f-0x9f is a log
    # injection vector (adversarial-verify finding)
    if (
        len(tenant_id) > MAX_TENANT_LEN
        or any(ord(c) < 0x20 or 0x7F <= ord(c) <= 0x9F for c in tenant_id)
    ):
        raise GuardRejection(422, "tenant_id is invalid", "tenant_id が不正です")
    if not isinstance(product, str) or product not in VALID_PRODUCTS:
        raise GuardRejection(
            422,
            "product must be exactly 'corporate' or 'education'",
            "product は 'corporate' または 'education' のみ有効です",
        )
    return tenant_id, product


# ── upload-shape guards ──────────────────────────────────────────────────────
def check_upload_size(data: bytes) -> None:
    if len(data) > MAX_UPLOAD_BYTES:
        raise GuardRejection(
            413,
            f"file exceeds the {MAX_UPLOAD_BYTES // (1024 * 1024)}MB upload cap",
            f"ファイルが上限 {MAX_UPLOAD_BYTES // (1024 * 1024)}MB を超えています",
        )


def check_forbidden_extension(filename: str) -> None:
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext in FORBIDDEN_EXTENSIONS:
        raise GuardRejection(
            415,
            f".{ext} is not supported (vector formats are not accepted)",
            f".{ext} 形式には対応していません（ベクター形式は受け付けられません）",
        )
    if ext in DEFERRED_EXTENSIONS:
        raise GuardRejection(
            415,
            f".{ext} ingest is not yet available on-prem (PDF and text only for now)",
            f".{ext} の取り込みは現在オンプレミスで未対応です（当面 PDF とテキストのみ）",
        )


def check_zip_bomb(data: bytes) -> None:
    """Pre-expand inspection of zip containers (docx/xlsx ARE zips): declared
    decompressed size + member count, BEFORE any extraction.

    NOTE (adversarial-verify finding): ZIP is a TAIL-anchored format (readers
    locate the End-Of-Central-Directory by scanning from the end), so a
    leading-byte ``startswith(b"PK")`` sniff fails OPEN — prepend any junk
    byte and the archive still extracts in LibreOffice while skipping this
    guard. So we ALWAYS attempt the inspection; a genuine non-zip raises
    BadZipFile and passes through (the parser lane rejects it with context)."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            infos = zf.infolist()
            if len(infos) > MAX_ZIP_MEMBERS:
                raise GuardRejection(
                    413,
                    f"archive has too many members (> {MAX_ZIP_MEMBERS})",
                    f"アーカイブのメンバー数が上限（{MAX_ZIP_MEMBERS}）を超えています",
                )
            total = sum(i.file_size for i in infos)
            if total > MAX_DECOMPRESSED_BYTES:
                raise GuardRejection(
                    413,
                    "archive decompresses beyond the allowed size",
                    "アーカイブの展開後サイズが上限を超えています",
                )
    except zipfile.BadZipFile:
        # not actually a zip (e.g. a PDF starting with PK is impossible, but
        # a corrupt docx is) — the parser lane will reject it with context
        return


def check_page_count(page_count: int) -> None:
    if page_count > MAX_PAGES:
        raise GuardRejection(
            413,
            f"document exceeds the {MAX_PAGES}-page cap",
            f"ページ数が上限（{MAX_PAGES}ページ）を超えています",
        )


# ── THE HIGH FIX: per-page pixel budget on rasterization ────────────────────
def check_pixel_budget(page_width_pt: float, page_height_pt: float, dpi: float) -> None:
    """EVERY rasterization call site (LiteParse screenshot, pypdfium2 render,
    asset crops) goes through this BEFORE rendering. A huge MediaBox at high
    dpi is a memory bomb that no file-size cap can see."""
    if dpi <= 0 or dpi > MAX_DPI:
        raise GuardRejection(
            422,
            f"dpi must be in (0, {MAX_DPI:g}]",
            f"dpi は (0, {MAX_DPI:g}] の範囲で指定してください",
        )
    pixels = page_width_pt * page_height_pt * (dpi / 72.0) ** 2
    if pixels > PIXEL_BUDGET_PER_PAGE:
        raise GuardRejection(
            413,
            "page exceeds the per-page pixel budget at the requested dpi",
            "ページが指定 dpi におけるピクセル上限を超えています",
        )


# ── text hygiene ─────────────────────────────────────────────────────────────
def scrub_nul(text: str) -> str:
    """Postgres TEXT rejects 0x00 — scrub before the text leaves the sidecar."""
    return text.replace("\x00", "") if "\x00" in text else text
