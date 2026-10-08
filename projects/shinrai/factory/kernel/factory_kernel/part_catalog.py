"""Deterministic labeled-part catalog extraction for multi-part drawings."""
from __future__ import annotations

import re
from typing import Any

_CIRCLED = "①②③④⑤⑥⑦⑧⑨⑩"
#: An item marker, NOT the integer part of a decimal. The `(?!\d)` after the separator is
#: the whole difference: measured 2026-09-07 on complex_drawing_2, the dimensions 31.65,
#: 36.75, 55.1, 45.1 and 12.7 each matched as a numbered part, producing a six-part
#: catalog on a sheet whose parts are not numbered at all — and the pipeline then read
#: one of those fragments INSTEAD of the 500 x 480 panel the sheet is about. Circled
#: numerals need no such guard; nothing else on a drawing is written with them.
_MARKER = re.compile(
    rf"(?im)^(?:\s*#+\s*(?:\d+(?:\.\d+)*)?\s*)?"
    rf"(?:Item\s*)?(?P<label>[{_CIRCLED}]|\d{{1,2}}[.)、:：](?!\d))"
    rf"\s*(?::|：|-)?\s*(?P<title>[^\n]{{0,80}})"
)
#: A numbered item needs a NAME. A "title" that is only digits and separators is the rest
#: of a number split across OCR tokens, not a part.
_NUMERIC_TITLE = re.compile(r"^[\d\s.,)(\-–—:：]*$")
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


#: A heading that opens a list of NOTES, not of parts.
_NOTES_HEADING = re.compile(r"(?i)(注意事項|注記|備考|特記事項|\bnotes?\b|\bremarks?\b)")


def _mask_notes_blocks(text: str) -> str:
    """The text with every numbered NOTES block blanked, positions preserved.

    `1. バリ取りの事 / 2. 指示なき角はC0.5` is a list of instructions, and it was read as
    a two-part catalog: the sheet became "multi-part", autoselect cut the text down to one
    note's excerpt and cropped the page around it (audit 2026-09-24, G3). Verify's own
    part counter learned to skip notes lines on 2026-09-12; the catalog never did. A
    block runs from its heading to the next blank line or markdown heading. Blanked with
    spaces, so match offsets still index the original text.
    """
    out: list[str] = []
    in_notes = False
    for line in (text or "").split("\n"):
        stripped = line.strip()
        if _NOTES_HEADING.search(stripped) and len(stripped) <= 40:
            in_notes = True
            out.append(" " * len(line))
            continue
        if in_notes and (not stripped or stripped.startswith("#")):
            in_notes = False
        out.append(" " * len(line) if in_notes else line)
    return "\n".join(out)


def extract_part_catalog(text: str) -> list[dict[str, Any]]:
    """Return ordered labeled parts with page and bounded OCR excerpt."""
    blob = text or ""
    scan = _mask_notes_blocks(blob)
    matches = list(_MARKER.finditer(scan))
    if len({m.group("label").rstrip(".)、") for m in matches}) < 2:
        matches = list(_INLINE_CIRCLED.finditer(scan))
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
        if label not in _CIRCLED and _NUMERIC_TITLE.match(title):
            seen.discard(pid)
            continue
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



# ── locating the parts on the page ─────────────────────────────────────────
#
# The catalog above is TEXT: it knows there is a ① and a ② and what the sheet says
# about each. It does not know where they are drawn, so a selected part was scoped by
# its OCR excerpt while every image lane kept reading the whole sheet — which is how a
# two-part sheet came back "multi_part_drawing, no entities". The ink lane clusters the
# page's ink into view regions and the OCR regions position every marker; each ink
# region belongs to the nearest marker, and a part's bbox is the union of its regions.

_LABEL_TOKEN = re.compile(r"^\s*(?:\(?\s*)?(?P<label>[①②③④⑤⑥⑦⑧⑨⑩]|\d{1,2})\s*[.)、:：\-]?\s*")


def _label_of(part: dict[str, Any]) -> str:
    """The bare label a marker region would start with: ``①`` or ``2``."""
    raw = str(part.get("label") or "").strip()
    m = _LABEL_TOKEN.match(raw)
    return m.group("label") if m else raw[:1]


#: A number that is the START OF A CALLOUT, not a part marker: `2-φ6`, `2.3`, `1:1`,
#: `2x3`, `4φ9`. `_LABEL_TOKEN` accepted all of them as labels 2 / 1 / 4, the first match
#: in region order became the part's anchor, and a part's box and crop could be built
#: around a hole callout on another part's view (audit 2026-09-24, G3).
_NOT_A_MARKER = re.compile(
    r"^\s*\d{1,2}\s*(?:[.,]\d|[:：]\s*\d|[-‐xX×*]\s*[φΦØø∅の$\d]|[φΦØø∅])"
)


def _matches_label(text: str, label: str) -> bool:
    if _NOT_A_MARKER.match(text or ""):
        return False
    m = _LABEL_TOKEN.match(text or "")
    if not m:
        return False
    got = m.group("label")
    if got == label:
        return True
    # ② as text, or "2" — the circled digits map to their index.
    if got in _CIRCLED and label.isdigit():
        return str(_CIRCLED.index(got) + 1) == label
    if label in _CIRCLED and got.isdigit():
        return str(_CIRCLED.index(label) + 1) == got
    return False


def _union(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> tuple[float, float, float, float]:
    return (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))


def _distance(point: tuple[float, float], box: tuple[float, float, float, float]) -> float:
    px, py = point
    dx = max(box[0] - px, 0.0, px - box[2])
    dy = max(box[1] - py, 0.0, py - box[3])
    return (dx * dx + dy * dy) ** 0.5


def locate_parts(
    catalog: list[dict[str, Any]],
    markers: list[tuple[str, tuple[float, float, float, float]]],
    ink_regions: list[tuple[float, float, float, float]],
    *,
    page: int = 1,
    pad: float = 0.02,
    max_reach: float = 0.35,
) -> list[dict[str, Any]]:
    """Give each catalog entry on ``page`` a normalised ``bbox`` from the ink.

    ``markers``: ``(text, bbox)`` for every positioned text region on the page;
    ``ink_regions``: the page's ink clusters (``view_segment``). A region joins the
    marker it is nearest to, within ``max_reach`` of the page; a part with no ink near
    its marker keeps ``bbox: None`` and stays a text-only entry. Never raises.
    """
    out = [dict(p) for p in catalog]
    on_page = [p for p in out if int(p.get("page") or 1) == page]
    if not on_page or not markers:
        return out
    anchors: dict[str, tuple[float, float, float, float]] = {}
    for p in on_page:
        label = _label_of(p)
        for text, box in markers:
            if _matches_label(text, label):
                anchors[p["id"]] = box
                break
    if not anchors:
        return out
    assigned: dict[str, tuple[float, float, float, float]] = {pid: box for pid, box in anchors.items()}
    pending: list[tuple[float, float, float, float]] = []
    for region in ink_regions:
        best: tuple[float, str] | None = None
        for pid, box in anchors.items():
            centre = ((box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0)
            d = _distance(centre, region)
            if best is None or d < best[0]:
                best = (d, pid)
        if best is None or best[0] > max_reach:
            pending.append(region)
            continue
        assigned[best[1]] = _union(assigned[best[1]], region)
    # Growth: ink that touches a part's region belongs to it — a tall part's lower
    # dimension row is far from the marker and adjacent to the part. Until stable.
    touch = 0.03
    changed = True
    while changed and pending:
        changed = False
        for region in list(pending):
            for pid, box in assigned.items():
                if _distance(((region[0] + region[2]) / 2.0, (region[1] + region[3]) / 2.0), box) <= touch or (
                    region[0] - touch <= box[2] and region[2] + touch >= box[0]
                    and region[1] - touch <= box[3] and region[3] + touch >= box[1]
                ):
                    assigned[pid] = _union(box, region)
                    pending.remove(region)
                    changed = True
                    break
    for p in on_page:
        box = assigned.get(p["id"])
        if box is None:
            continue
        x0, y0, x1, y1 = box
        p["bbox"] = [
            round(max(0.0, x0 - pad), 4), round(max(0.0, y0 - pad), 4),
            round(min(1.0, x1 + pad), 4), round(min(1.0, y1 + pad), 4),
        ]
    return out
