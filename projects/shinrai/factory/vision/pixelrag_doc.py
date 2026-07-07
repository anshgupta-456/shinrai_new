"""PixelRAG + Unlimited-OCR doc lane — pixel-native genius markdown per page.

Adapted from StarTrail-org/PixelRAG (pixel tiles preserve layout) and
baidu/Unlimited-OCR (long-horizon verbatim baseline). On-prem only — no cloud API.

Pipeline:
  1. Page images (factory-render PNGs or single image upload)
  2. Unlimited-OCR → baseline markdown with <PAGE> markers
  3. Per-page Qwen3.5-9B fusion: pixel tile + OCR slice → genius markdown
  4. Stitch <PAGE>-separated document for SketchIR / GBrain / designer

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import asyncio
import base64
import os
import re
from pathlib import Path
from typing import Any

import httpx

from doc_vision_markdown import DEFAULT_DOC_URL, DEFAULT_MODEL, TIMEOUT_S, _mime

SKILL_PATH = Path(__file__).resolve().parent / "skills" / "doc_genius_markdown.md"

UNLIMITED_OCR_URL = os.environ.get(
    "FACTORY_UNLIMITED_OCR_URL", os.environ.get("SHINRAI_UNLIMITED_OCR_URL", "")
).strip().rstrip("/")
UNLIMITED_OCR_TIMEOUT = float(os.environ.get("FACTORY_UNLIMITED_OCR_TIMEOUT", "300"))
QWEN9B_DOC_URL = os.environ.get(
    "FACTORY_QWEN9B_DOC_URL", os.environ.get("SHINRAI_QWEN9B_DOC_URL", DEFAULT_DOC_URL)
).strip().rstrip("/")
QWEN9B_DOC_MODEL = os.environ.get(
    "FACTORY_QWEN9B_DOC_MODEL", os.environ.get("SHINRAI_QWEN9B_DOC_MODEL", DEFAULT_MODEL)
)
MAX_PAGES = int(os.environ.get("FACTORY_PIXELRAG_MAX_PAGES", os.environ.get("SHINRAI_PIXELRAG_MAX_PAGES", "20")))
COMPLEX_MAX_PAGES = int(os.environ.get("FACTORY_PIXELRAG_COMPLEX_MAX_PAGES", "12"))
MAX_TOKENS = int(os.environ.get("FACTORY_PIXELRAG_MAX_TOKENS", os.environ.get("SHINRAI_PIXELRAG_MAX_TOKENS", "8192")))
PAGE_CONCURRENCY = max(1, int(os.environ.get("FACTORY_PIXELRAG_CONCURRENCY", "2")))
FUSE_TIMEOUT = float(os.environ.get("FACTORY_PIXELRAG_TIMEOUT", str(TIMEOUT_S)))

_PAGE_SPLIT = re.compile(r"<PAGE>\s*", re.IGNORECASE)


def _load_skill() -> str:
    try:
        return SKILL_PATH.read_text(encoding="utf-8")
    except OSError:
        return (
            "Reproduce this manufacturing drawing page as faithful Markdown. "
            "Preserve dimensions, tables, handwriting, and diagrams. Image wins over OCR."
        )


def _split_baseline_pages(md: str, page_count: int) -> list[str]:
    if not md.strip():
        return [""] * page_count
    parts = [p.strip() for p in _PAGE_SPLIT.split(md) if p.strip()]
    if not parts:
        return [md.strip()] + [""] * max(0, page_count - 1)
    if len(parts) >= page_count:
        return parts[:page_count]
    # Pad short splits — UOCR sometimes omits trailing empty pages.
    while len(parts) < page_count:
        parts.append("")
    return parts


async def _unlimited_ocr_baseline(source: Path) -> str | None:
    if not UNLIMITED_OCR_URL:
        return None
    data = source.read_bytes()
    files = {"file": (source.name, data, "application/octet-stream")}
    try:
        async with httpx.AsyncClient(timeout=UNLIMITED_OCR_TIMEOUT) as client:
            resp = await client.post(
                f"{UNLIMITED_OCR_URL}/v1/parse",
                params={"filename": source.name},
                files=files,
            )
            if resp.status_code >= 400:
                return None
            md = str(resp.json().get("markdown") or "").strip()
            return md or None
    except Exception:
        return None


def _vision_user_content(page_path: Path, ocr_slice: str, page_num: int, total: int) -> list[dict]:
    skill = _load_skill()
    data = base64.b64encode(page_path.read_bytes()).decode("ascii")
    prompt = (
        f"Synthesize page {page_num} of {total}.\n\n"
        f"## OCR baseline (verify against the image; image wins on conflict)\n\n"
        f"{ocr_slice or '[no OCR text for this page]'}\n\n"
        "## Task\n"
        "Output genius Markdown for this page only."
    )
    return [
        {"type": "text", "text": prompt},
        {
            "type": "image_url",
            "image_url": {"url": f"data:{_mime(page_path)};base64,{data}"},
        },
    ]


async def _fuse_one_page(
    page_path: Path,
    ocr_slice: str,
    *,
    page_num: int,
    total: int,
    doc_url: str,
    model: str,
) -> str | None:
    base = doc_url.rstrip("/")
    if not base:
        return None
    api = base if base.endswith("/v1") else f"{base}/v1"
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": _load_skill()},
            {
                "role": "user",
                "content": _vision_user_content(page_path, ocr_slice, page_num, total),
            },
        ],
        "temperature": 0.05,
        "max_tokens": MAX_TOKENS,
        "chat_template_kwargs": {"enable_thinking": False},
    }
    try:
        async with httpx.AsyncClient(timeout=FUSE_TIMEOUT) as client:
            resp = await client.post(f"{api}/chat/completions", json=payload)
            if resp.status_code >= 400:
                return None
            body = resp.json()
            choice = body.get("choices") or [{}]
            msg = (choice[0] or {}).get("message") or {}
            text = str(msg.get("content") or "").strip()
            if not text and msg.get("reasoning_content"):
                text = str(msg["reasoning_content"]).strip()
            return text or None
    except Exception:
        return None


def _tier_max_pages(page_count: int, source_name: str = "") -> int:
    """Cap PixelRAG fan-in on complex multi-page fabrication PDFs."""
    name = (source_name or "").lower()
    complex_hints = ("complex", "曲げ", "bend", "板金", "bracket", "展開")
    if page_count > 10 or any(h in name for h in complex_hints):
        return min(MAX_PAGES, COMPLEX_MAX_PAGES)
    return MAX_PAGES


def _resolve_page_paths(
    source: Path,
    vision_pages: list[Path] | None,
) -> list[Path]:
    page_count = len(vision_pages) if vision_pages else 1
    cap = _tier_max_pages(page_count, source.name)
    if vision_pages:
        return vision_pages[:cap]
    if source.is_file() and source.suffix.lower() != ".pdf":
        return [source]
    return [source]


async def pixelrag_doc_markdown(
    source: Path,
    *,
    vision_pages: list[Path] | None = None,
    doc_url: str | None = None,
    model: str | None = None,
) -> tuple[str | None, dict[str, Any]]:
    """Return (stitched markdown, metadata) or (None, {}) on total failure."""
    pages = _resolve_page_paths(source, vision_pages)
    if not pages:
        return None, {}

    ocr_path = source if source.suffix.lower() == ".pdf" or not vision_pages else pages[0]
    baseline = await _unlimited_ocr_baseline(ocr_path)
    ocr_slices = _split_baseline_pages(baseline or "", len(pages))

    base_url = (doc_url or QWEN9B_DOC_URL).strip()
    vlm_model = model or QWEN9B_DOC_MODEL
    sem = asyncio.Semaphore(PAGE_CONCURRENCY)

    async def _run(i: int, page_path: Path) -> tuple[int, str]:
        async with sem:
            fused = await _fuse_one_page(
                page_path,
                ocr_slices[i] if i < len(ocr_slices) else "",
                page_num=i + 1,
                total=len(pages),
                doc_url=base_url,
                model=vlm_model,
            )
        if fused:
            return i, fused
        # Fail-soft: keep OCR slice for this page if fusion fails.
        fallback = ocr_slices[i] if i < len(ocr_slices) else ""
        return i, fallback or f"[page {i + 1}: vision fusion unavailable]"

    results = await asyncio.gather(*[_run(i, p) for i, p in enumerate(pages)])
    results.sort(key=lambda row: row[0])
    page_mds = [text for _, text in results]

    if not any(t.strip() and not t.startswith("[page") for t in page_mds):
        if baseline:
            return baseline, {"lane": "pixelrag", "fallback": "unlimited-ocr-only"}
        return None, {}

    stitched = "\n<PAGE>\n".join(page_mds)
    meta: dict[str, Any] = {
        "lane": "pixelrag",
        "page_count": len(pages),
        "baseline_chars": len(baseline or ""),
        "fused_pages": sum(1 for t in page_mds if t and not t.startswith("[page")),
        "unlimited_ocr": bool(baseline),
    }
    return stitched, meta
