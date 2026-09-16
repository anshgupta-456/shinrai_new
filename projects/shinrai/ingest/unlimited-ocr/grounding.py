"""Unlimited-OCR grounding — parse tags, map 0–999 boxes onto the page.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

The model emits `<|ref|>label<|/ref|><|det|>[box]<|/det|>` and
`<|det|>label [box]<|/det|>content`. Upstream `modeling_unlimitedocr.py`
converts with `x / 999 * image_width`. That image is the page the caller
sent (the Stage 1 PNG). The 1024 resize is the model's internal input;
boxes are document-normalised 0–999, not pixels on the resized tensor.

Default `/v1/parse` still strips every tag. `?grounding=true` keeps the
same clean markdown and adds `items`.
"""
from __future__ import annotations

import ast
import re
from typing import Sequence

PROMPT = "<image>Multi page parsing."
GROUNDING_PROMPT = "<image><|grounding|>Multi page parsing."
DET_MAX = 999.0
COORD_SPACE = "norm_999"

_REF_DET = re.compile(r"<\|ref\|>(.*?)<\|/ref\|><\|det\|>(.*?)<\|/det\|>", re.DOTALL)
_DET = re.compile(r"<\|det\|>(.*?)<\|/det\|>", re.DOTALL)
_NON_TEXT = re.compile(r"\[Non-Text\]", re.IGNORECASE)


def clean_markdown(md: str) -> str:
    if not md:
        return md
    md = _REF_DET.sub("", md)
    md = _DET.sub("", md)
    md = md.replace("\\coloneqq", ":=").replace("\\eqqcolon", "=:")
    md = _NON_TEXT.sub("", md)
    md = re.sub(r"[ \t]+\n", "\n", md)
    md = re.sub(r"\n{3,}", "\n\n", md)
    return md.strip()


def wrap_pages(md: str) -> str:
    if not md:
        return ""
    if "<PAGE>" in md:
        cleaned = tuple(clean_markdown(part) for part in md.split("<PAGE>"))
        kept = tuple(part for part in cleaned if part)
        return "<PAGE>\n" + "\n<PAGE>\n".join(kept) if kept else ""
    cleaned = clean_markdown(md)
    return "<PAGE>\n" + cleaned if cleaned else ""


def parse_response(
    raw: str,
    page_sizes: Sequence[tuple[int, int]],
    *,
    grounding: bool,
) -> dict:
    markdown = wrap_pages(raw)
    bodies = {False: {"markdown": markdown}}
    bodies[True] = {"markdown": markdown, "items": list(parse_items(raw, page_sizes))}
    return bodies[bool(grounding)]


def parse_items(
    raw: str,
    page_sizes: Sequence[tuple[int, int]],
) -> tuple[dict, ...]:
    pages = _page_blocks(raw)
    return tuple(
        item
        for index, block in enumerate(pages, start=1)
        for item in _page_items(block, index, _size_for(index, page_sizes))
    )


def norm_999_to_page_px(
    box: tuple[float, float, float, float],
    width: float,
    height: float,
) -> tuple[float, float, float, float]:
    x0, y0, x1, y1 = box
    return (
        x0 / DET_MAX * width,
        y0 / DET_MAX * height,
        x1 / DET_MAX * width,
        y1 / DET_MAX * height,
    )


def page_px_to_norm_999(
    box: tuple[float, float, float, float],
    width: float,
    height: float,
) -> tuple[float, float, float, float]:
    x0, y0, x1, y1 = box
    return (
        x0 / width * DET_MAX,
        y0 / height * DET_MAX,
        x1 / width * DET_MAX,
        y1 / height * DET_MAX,
    )


def _page_blocks(raw: str) -> tuple[str, ...]:
    parts = tuple(part for part in raw.split("<PAGE>") if part.strip())
    return parts or ((raw,) if raw else ())


def _size_for(page: int, page_sizes: Sequence[tuple[int, int]]) -> tuple[float, float]:
    sizes = tuple(page_sizes) or ((DET_MAX, DET_MAX),)
    index = min(max(page, 1), len(sizes)) - 1
    width, height = sizes[index]
    return (float(width) or DET_MAX, float(height) or DET_MAX)


def _page_items(block: str, page: int, size: tuple[float, float]) -> tuple[dict, ...]:
    claimed = tuple((m.start(), m.end()) for m in _REF_DET.finditer(block))
    from_ref = tuple(_item_from_ref(block, match, page, size) for match in _REF_DET.finditer(block))
    from_det = tuple(
        _item_from_det(block, match, page, size)
        for match in _DET.finditer(block)
        for _ in (1,)
        if not _overlaps(match.start(), match.end(), claimed)
    )
    return tuple(item for item in from_ref + from_det if item is not None)


def _overlaps(start: int, end: int, claimed: tuple[tuple[int, int], ...]) -> bool:
    hits = tuple(1 for a, b in claimed if start < b and end > a)
    return bool(hits)


def _item_from_ref(block: str, match: re.Match, page: int, size: tuple[float, float]) -> dict | None:
    return _item(block, match, page, size, label=match.group(1).strip(), box_raw=match.group(2))


def _item_from_det(block: str, match: re.Match, page: int, size: tuple[float, float]) -> dict | None:
    parsed = _split_det_inner(match.group(1))
    handlers = {True: lambda: _item(block, match, page, size, label=parsed[0], box_raw=parsed[1])}
    return handlers.get(parsed is not None, lambda: None)()


def _split_det_inner(inner: str) -> tuple[str, str] | None:
    text = inner.strip()
    if text.startswith("["):
        return ("text", text)
    match = re.match(r"([A-Za-z_][\w-]*)\s+(\[.*\])\s*$", text, re.DOTALL)
    return (match.group(1), match.group(2)) if match else None


def _item(
    block: str,
    match: re.Match,
    page: int,
    size: tuple[float, float],
    *,
    label: str,
    box_raw: str,
) -> dict | None:
    box = _bbox(box_raw)
    if box is None:
        return None
    x0, y0, x1, y1 = norm_999_to_page_px(box, size[0], size[1])
    return {
        "text": _trailing_text(block, match.end()),
        "bbox": [x0, y0, x1, y1],
        "label": label or "text",
        "page": page,
        "coord_space": COORD_SPACE,
    }


def _trailing_text(block: str, start: int) -> str:
    stop = block.find("<|", start)
    end = len(block) if stop < 0 else stop
    return block[start:end].strip()


def _bbox(raw: str) -> tuple[float, float, float, float] | None:
    try:
        value = ast.literal_eval(raw.strip())
    except (SyntaxError, ValueError):
        return None
    return _bbox_from_value(value)


def _bbox_from_value(value) -> tuple[float, float, float, float] | None:
    if _is_xyxy(value):
        return tuple(float(v) for v in value)
    if _is_quad(value):
        xs = tuple(float(pt[0]) for pt in value)
        ys = tuple(float(pt[1]) for pt in value)
        return (min(xs), min(ys), max(xs), max(ys))
    if isinstance(value, (list, tuple)) and value:
        return _bbox_from_value(value[0])
    return None


def _is_xyxy(value) -> bool:
    return (
        isinstance(value, (list, tuple))
        and len(value) == 4
        and all(isinstance(v, (int, float)) for v in value)
    )


def _is_quad(value) -> bool:
    return (
        isinstance(value, (list, tuple))
        and len(value) >= 2
        and all(isinstance(pt, (list, tuple)) and len(pt) == 2 for pt in value)
        and all(isinstance(v, (int, float)) for pt in value for v in pt)
    )
