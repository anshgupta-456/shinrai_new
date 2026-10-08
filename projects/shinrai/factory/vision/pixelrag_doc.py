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
import json
import os
import re
import time
from pathlib import Path
from typing import Any

import httpx

from doc_vision_markdown import DEFAULT_DOC_URL, DEFAULT_MODEL, TIMEOUT_S, _mime
from factory_kernel.document_context import (
    counts_toward_loop,
    doc_text_looped,
    line_has_content,
    score_page_for_drawing,
)

SKILL_PATH = Path(__file__).resolve().parent / "skills" / "doc_genius_markdown.md"

UNLIMITED_OCR_URL = os.environ.get(
    "FACTORY_UNLIMITED_OCR_URL", os.environ.get("SHINRAI_UNLIMITED_OCR_URL", "")
).strip().rstrip("/")
# Prefer explicit env; never inherit a hard-coded llm-qwen9b DNS default.
QWEN9B_DOC_URL = (
    os.environ.get("FACTORY_QWEN9B_DOC_URL")
    or os.environ.get("SHINRAI_QWEN9B_DOC_URL")
    or DEFAULT_DOC_URL
    or ""
).strip().rstrip("/")
QWEN9B_DOC_MODEL = os.environ.get(
    "FACTORY_QWEN9B_DOC_MODEL", os.environ.get("SHINRAI_QWEN9B_DOC_MODEL", DEFAULT_MODEL)
)
MAX_TOKENS = int(os.environ.get("FACTORY_PIXELRAG_MAX_TOKENS", os.environ.get("SHINRAI_PIXELRAG_MAX_TOKENS", "8192")))


def _page_concurrency() -> int:
    raw = os.environ.get("FACTORY_PIXELRAG_CONCURRENCY") or os.environ.get("SHINRAI_AGENT_PARALLEL") or "8"
    try:
        n = int(raw)
    except ValueError:
        n = 8
    return max(1, min(n, 16))


PAGE_CONCURRENCY = _page_concurrency()
FUSE_TIMEOUT = float(os.environ.get("FACTORY_PIXELRAG_TIMEOUT", str(TIMEOUT_S)))
VISION_SCORE_MIN = float(os.environ.get("FACTORY_PIXELRAG_VISION_SCORE_MIN", "4"))
VISION_TEXT_MIN_CHARS = max(0, int(os.environ.get("FACTORY_PIXELRAG_VISION_TEXT_MIN_CHARS", "80")))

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


def _vision_page_indices(ocr_slices: list[str], page_count: int) -> list[int]:
    """Select pages that need pixel-native review after all-page OCR."""
    if page_count <= 1:
        return [0]
    selected: list[int] = []
    for index in range(page_count):
        text = ocr_slices[index].strip() if index < len(ocr_slices) else ""
        if len(text) < VISION_TEXT_MIN_CHARS or score_page_for_drawing(text) >= VISION_SCORE_MIN:
            selected.append(index)
    return selected


def _document_lane_url(url: str | None) -> str | None:
    """The document lane's URL, or ``None`` when it is switched off.

    This deployment turns Unlimited-OCR off by pointing `FACTORY_UNLIMITED_OCR_URL` at
    `http://127.0.0.1:1` — an unroutable loopback port. `if not URL` does not catch that,
    so every page dialled a service that cannot answer: four attempts per multi-part job,
    each one appearing in the trace as a document lane that was consulted (2026-09-15).
    """
    raw = (url or "").strip()
    if not raw:
        return None
    import re as _re

    if _re.search(r"//(127\.0\.0\.1|localhost|0\.0\.0\.0):(0|1)(/|$)", raw):
        return None
    return raw


async def _unlimited_ocr_baseline(
    source: Path,
    pages: list[Path] | None = None,
) -> str | None:
    """Verbatim OCR baseline for the whole document.

    Unlimited-OCR reads page images; a PDF comes back 200 with empty markdown,
    so ``pages`` (the rendered PNGs) carries the baseline in that case.
    """
    if _document_lane_url(UNLIMITED_OCR_URL) is None:
        return None
    from factory_ocr import unlimited_ocr_markdown

    return await unlimited_ocr_markdown(source, vision_pages=pages)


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


#: Temperature for the ONE retry a looped page is allowed. `0` disables the retry
#: entirely and restores the older behaviour exactly.
def _retry_temperature() -> float:
    try:
        return float(os.environ.get("FACTORY_DOC_LOOP_RETRY_TEMPERATURE", "0.2"))
    except (TypeError, ValueError):
        return 0.2


#: A reply that ends in the same line, or the same block of lines, repeated this many
#: lines running has stopped reading the page.
#:
#: MEASURED 2026-09-25 on 074-260702-7131-NAM (manual upload). Page 1 came back as
#: 36,528 characters and page 4 as 28,540. Nearly all of each was one ASCII-art line,
#: `|          |          |          |`, repeated until `max_tokens` ran out: about 2 min
#: 45 s per page, half of an 11-minute job, spent generating a line no reader uses.
#: `doc_text_looped` never saw it, and should not have. It skips table rules and borders
#: on purpose, because a bordered table repeats those by design.
LOOP_TAIL_LINES = 24
#: The longest repeating block looked for, in lines.
LOOP_MAX_PERIOD = 40
#: A block with no content at all (rules, borders, pipes) is cut only after this many
#: lines. A drawn box can repeat its border for a screenful and then carry on with the
#: hole table, and a stop is final: whatever the model would have written after it is
#: never read. The measured loop ran about 800 lines, so 80 still saves nearly all of it.
LOOP_BLANK_LINES = 80
#: A block `doc_text_looped` counts is stopped only after this many copies running. A
#: multi-part sheet really does repeat its part table (it scores 0.125 on that check,
#: against 0.30 to call a loop), and mid-reply, before the rest of the page dilutes it,
#: two or three copies can briefly read higher.
LOOP_COUNTED_COPIES = 8
#: A repeating block of SHORT content lines (`| 10 |`, `- R5`) is not counted by
#: `doc_text_looped` at all. Stopping it early changes no verdict downstream, but a short
#: numeric block can repeat innocently a few times, so it has to repeat far longer first.
LOOP_SHORT_LINES = 200


def repeating_tail(lines: list[str]) -> tuple[int, int] | None:
    """``(period, copies)`` of the block ``lines`` END by repeating, or ``None``.

    Only the tail is looked at. A page that repeats a row in its middle and then moves on
    has not looped; a reply that is still repeating at its end has.
    """
    n = len(lines)
    for period in range(1, min(LOOP_MAX_PERIOD, n // 3) + 1):
        unit = lines[n - period:]
        copies, start = 1, n - period
        while start - period >= 0 and lines[start - period:start] == unit:
            copies += 1
            start -= period
        if copies >= 3 and copies * period >= LOOP_TAIL_LINES:
            return period, copies
    return None


def loop_cut(lines: list[str]) -> tuple[str, int, int] | None:
    """Where to stop a reply that has started repeating itself.

    Returns ``(text to keep, period, copies)``, or ``None`` to keep reading. ``lines`` are
    the reply's COMPLETE lines so far, as generated.

    The cut is only ever made where letting the model run on to ``max_tokens`` would not
    change what any reader downstream concludes:

    * a block with NO content at all (rules, borders, pipes, blank runs) is cut back to
      one copy after `LOOP_BLANK_LINES`. `doc_text_looped` and every number-miner skip
      those lines already;
    * a block `doc_text_looped` COUNTS is stopped only after `LOOP_COUNTED_COPIES`
      copies AND once that check already calls the reply looped. More copies only push
      its ratio higher, so the verdict (re-read once off greedy, then discard) is the one
      the full reply would have got. The copies are kept so the caller can still see it;
    * a block of short content lines, which that check does not count, is stopped after
      `LOOP_SHORT_LINES` and kept as generated.
    """
    tail = repeating_tail([ln.rstrip() for ln in lines])
    if tail is None:
        return None
    period, copies = tail
    unit = lines[-period:]
    if not any(line_has_content(ln) for ln in unit):
        if copies * period < LOOP_BLANK_LINES:
            return None
        keep = lines[: len(lines) - period * (copies - 1)]
        return "\n".join(keep), period, copies
    if any(counts_toward_loop(ln) for ln in unit):
        if copies < LOOP_COUNTED_COPIES:
            return None
        text = "\n".join(lines)
        return (text, period, copies) if doc_text_looped(text)[0] else None
    if copies * period >= LOOP_SHORT_LINES:
        return "\n".join(lines), period, copies
    return None


async def _ask_once(
    client: Any,
    api: str,
    payload: dict,
    *,
    label: str = "",
    notes: dict | None = None,
) -> str | None:
    """One completion, or ``None``. Split out so the loop retry is the same question.

    STREAMED, so a reply that has started repeating itself can be stopped where it
    started instead of running on to ``max_tokens`` (see `loop_cut`). Leaving the stream
    closes the connection, and the model server abandons the generation. That matters
    twice over on a single-slot plane: the next page waits for the slot either way.

    The old whole-request timeout is kept. A reply still arriving after ``FUSE_TIMEOUT``
    seconds gives ``None``, as the non-streamed request's timeout did.
    """
    started = time.monotonic()
    lines: list[str] = []
    partial = ""
    reasoning: list[str] = []
    cut: tuple[str, int, int] | None = None
    body = dict(payload, stream=True)
    async with client.stream("POST", f"{api}/chat/completions", json=body) as resp:
        if resp.status_code >= 400:
            return None
        async for event in resp.aiter_lines():
            if time.monotonic() - started > FUSE_TIMEOUT:
                return None
            if not event.startswith("data:"):
                continue
            data = event[5:].strip()
            if data == "[DONE]":
                break
            try:
                chunk = json.loads(data)
            except ValueError:
                continue
            choice = (chunk.get("choices") or [{}])[0] or {}
            delta = choice.get("delta") or {}
            if delta.get("reasoning_content"):
                reasoning.append(str(delta["reasoning_content"]))
            piece = delta.get("content")
            if not piece:
                continue
            partial += str(piece)
            if "\n" not in partial:
                continue
            *done, partial = partial.split("\n")
            lines.extend(done)
            cut = loop_cut(lines)
            if cut is not None:
                break
    if cut is not None:
        text, period, copies = cut
        print(
            f"[factory] doc_lane {label or 'page'} was repeating a {period}-line block "
            f"({copies} copies); stopped at {len(text)} chars "
            f"after {time.monotonic() - started:.0f}s",
            flush=True,
        )
        if notes is not None:
            notes["repetition_stopped"] = {
                "period": period, "copies": copies, "kept_chars": len(text),
            }
        text = text.strip()
    else:
        text = "\n".join([*lines, partial]).strip()
    if not text and reasoning:
        text = "".join(reasoning).strip()
    return text or None


async def _fuse_one_page(
    page_path: Path,
    ocr_slice: str,
    *,
    page_num: int,
    total: int,
    doc_url: str,
    model: str,
    notes: dict | None = None,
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
        # GREEDY. A drawing read twice must read the same twice: this is an
        # extraction, not a generation, and there is no value in sampling among
        # phrasings of a dimension. MEASURED 2026-09-11 on ONE sheet across nine
        # runs at t=0.05/0.1 — the same page came back as a bullet list and as a
        # markdown table, at 1,129 and at 44,059 characters, and the deterministic
        # readers downstream resolved 1394 x 654 on some runs and 740 x 654 on
        # others. Every phrasing fixed below this line was chasing that variance.
        "temperature": float(os.environ.get("FACTORY_DOC_TEMPERATURE", "0")),
        "max_tokens": MAX_TOKENS,
        "chat_template_kwargs": {"enable_thinking": False},
    }
    try:
        async with httpx.AsyncClient(timeout=FUSE_TIMEOUT) as client:
            label = f"page {page_num}"
            text = await _ask_once(client, api, payload, label=label, notes=notes)
            if text is None:
                return None
            # A PAGE THAT LOOPED AT TEMPERATURE 0 WILL LOOP AGAIN AT TEMPERATURE 0.
            #
            # Degenerate repetition is what greedy decoding does when it gets stuck, and
            # the caller's answer to a looped read is to throw ALL of it away and carry
            # on with ingest OCR alone -- on 7098-TN that left the whole drawing with 187
            # characters (MEASURED 2026-09-15). Re-asking is only useful if something
            # about the sampling changes, so this is the one place a non-greedy sample
            # earns its keep: the greedy answer for THIS page is already discarded, so
            # the choice is not "stable vs variable", it is "something vs nothing".
            #
            # Narrow on purpose. One page, one retry, and only after a loop was detected;
            # the greedy default above is untouched for every page that reads cleanly,
            # which is the measurement that put it there.
            looped, _ratio = doc_text_looped(text)
            if not looped or _retry_temperature() <= 0:
                return text or None
            retry = dict(payload, temperature=_retry_temperature())
            second = await _ask_once(client, api, retry, label=f"{label} re-read", notes=notes)
            if second is None:
                return text or None
            again, _r2 = doc_text_looped(second)
            if again:
                return text or None          # both looped: the caller discards, as before
            print(
                f"[factory] doc_lane page {page_num} looped at t=0; "
                f"re-read at t={_retry_temperature()} is clean",
                flush=True,
            )
            return second or None
    except Exception:
        return None


def _resolve_page_paths(
    source: Path,
    vision_pages: list[Path] | None,
) -> list[Path]:
    if vision_pages:
        # Page completeness is a correctness gate. Context/latency controls
        # belong in the worker, never in source-page selection.
        return list(vision_pages)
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
    baseline = await _unlimited_ocr_baseline(ocr_path, pages)
    ocr_slices = _split_baseline_pages(baseline or "", len(pages))

    base_url = (doc_url or QWEN9B_DOC_URL).strip()
    vlm_model = model or QWEN9B_DOC_MODEL
    sem = asyncio.Semaphore(PAGE_CONCURRENCY)
    vision_indices = set(_vision_page_indices(ocr_slices, len(pages)))

    page_notes: dict[int, dict] = {}

    async def _run(i: int, page_path: Path) -> tuple[int, str]:
        async with sem:
            fused = await _fuse_one_page(
                page_path,
                ocr_slices[i] if i < len(ocr_slices) else "",
                page_num=i + 1,
                total=len(pages),
                doc_url=base_url,
                model=vlm_model,
                notes=page_notes.setdefault(i + 1, {}),
            )
        if fused:
            return i, fused
        # Fail-soft: keep OCR slice for this page if fusion fails.
        fallback = ocr_slices[i] if i < len(ocr_slices) else ""
        return i, fallback or f"[page {i + 1}: vision fusion unavailable]"

    fused_results = await asyncio.gather(*[_run(i, pages[i]) for i in sorted(vision_indices)])
    fused_by_index = dict(fused_results)
    page_mds = [
        fused_by_index.get(i, ocr_slices[i] or f"[page {i + 1}: vision fusion unavailable]")
        for i in range(len(pages))
    ]

    if not any(t.strip() and not t.startswith("[page") for t in page_mds):
        if baseline:
            return baseline, {"lane": "pixelrag", "fallback": "unlimited-ocr-only"}
        return None, {}

    stitched = "\n<PAGE>\n".join(page_mds)
    meta: dict[str, Any] = {
        "lane": "pixelrag",
        "page_count": len(pages),
        "baseline_chars": len(baseline or ""),
        "vision_pages": [index + 1 for index in sorted(vision_indices)],
        "ocr_only_pages": [index + 1 for index in range(len(pages)) if index not in vision_indices],
        "fused_pages": sum(
            1
            for index in vision_indices
            if fused_by_index.get(index, "") and not fused_by_index[index].startswith("[page")
        ),
        "unlimited_ocr": bool(baseline),
    }
    stopped = {
        page: note["repetition_stopped"]
        for page, note in sorted(page_notes.items())
        if note.get("repetition_stopped")
    }
    if stopped:
        meta["pages_stopped_repeating"] = stopped
    return stitched, meta
