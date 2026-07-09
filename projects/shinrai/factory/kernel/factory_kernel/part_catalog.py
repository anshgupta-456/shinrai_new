"""Deterministic labeled-part catalog extraction for multi-part drawings."""
from __future__ import annotations

import re
from typing import Any

_CIRCLED = "①②③④⑤⑥⑦⑧⑨⑩"
_MARKER = re.compile(
    rf"(?im)^(?:\s*#+\s*(?:\d+(?:\.\d+)*)?\s*)?"
    rf"(?:Item\s*)?(?P<label>[{_CIRCLED}]|\d{{1,2}}[.)、])"
    rf"\s*(?::|：|-)?\s*(?P<title>[^\n]{{0,80}})"
)
_INLINE_CIRCLED = re.compile(rf"(?P<label>[{_CIRCLED}])\s*(?P<title>[^\n]{{0,60}})")
_GLOBAL_SPEC = re.compile(
    r"(?im)^.*(?:材質|材料|material|板厚|thickness|製作数|数量|qty|表面|finish).*$"
)


def _part_id(label: str, index: int) -> str:
    clean = label.rstrip(".)、")
    if clean in _CIRCLED:
        return f"part-{_CIRCLED.index(clean) + 1:02d}"
    try:
        return f"part-{int(clean):02d}"
    except ValueError:
        return f"part-{index + 1:02d}"


def extract_part_catalog(text: str) -> list[dict[str, Any]]:
    """Return ordered labeled parts with page and bounded OCR excerpt."""
    blob = text or ""
    matches = list(_MARKER.finditer(blob))
    if len({m.group("label").rstrip(".)、") for m in matches}) < 2:
        matches = list(_INLINE_CIRCLED.finditer(blob))
    catalog: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, match in enumerate(matches):
        label = match.group("label").rstrip(".)、")
        pid = _part_id(label, index)
        if pid in seen:
            continue
        seen.add(pid)
        next_start = matches[index + 1].start() if index + 1 < len(matches) else len(blob)
        excerpt = blob[match.start() : next_start].strip()[:4000]
        page = max(1, blob[: match.start()].count("<PAGE>") + 1)
        title = (match.group("title") or "").strip(" *:#：-")
        catalog.append(
            {
                "id": pid,
                "label": f"{label} {title}".strip(),
                "page": page,
                "bbox": None,
                "ocr_excerpt": excerpt,
            }
        )
    return catalog if len(catalog) >= 2 else []


def select_part_text(text: str, part_id: str) -> str | None:
    """Scope OCR to one catalog part while retaining title-block manufacturing specs."""
    catalog = extract_part_catalog(text)
    chosen = next((part for part in catalog if part["id"] == part_id), None)
    if not chosen:
        return None
    globals_ = "\n".join(dict.fromkeys(m.group(0).strip() for m in _GLOBAL_SPEC.finditer(text or "")))
    return "\n".join(
        segment for segment in (globals_, f"SELECTED PART: {chosen['label']}", chosen["ocr_excerpt"]) if segment
    )

