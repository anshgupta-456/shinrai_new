"""Parts the sheet NUMBERS and draws one above another: where to cut the page between them.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

WHY. MEASURED 2026-11-26 on normaldrawing_2, a photographed hand sketch: page 1 draws part ① above part ②, page 2
parts ③ ④ ⑤ one under another, each under its own circled number. The page look counted them right (2 and 3) but
nothing on the page RULES them apart, so the splitters (`detect_parts_on_page` for parts side by side,
`detect_panels_on_page` for ruled panels) found no split and each page was read as one part: page 1's second part was
set aside, page 2's small parts were never read. Splitting every page that has white space across it would be wrong --
a part's plan above its own side view is ONE part (4586-HT's channel) -- and the OCR reads none of the handwritten
circled numbers.

WHAT. The page's own part numbers are the evidence, and each reader does what it does reliably:
  * THE MODEL reads the circled numbers -- how many parts the sheet numbers, and in what order. Its "how far down"
    is not used: MEASURED on page 2, it put ⑤ in the white between ④'s header line and ④'s drawing;
  * PIXELS find the rows of white that run right across the page (`white_bands`);
  * the cuts are the white bands that leave every piece with a part in it (never a lone line of text) and run through
    the most white. Fewer than two numbers, numbers that repeat, or no such cut, and the page is not split.
"""
from __future__ import annotations

from itertools import combinations
from pathlib import Path

from bar_face import INK_LEVEL, _gray, cv2, np

#: A row is white when at most this share of its pixels is ink (a photographed page has specks).
WHITE_ROW_INK = 0.002
#: A white band is at least this share of the page's height.
MIN_BAND = 0.008
#: The left and right margins left out of a row: a photographed page's own edge and its shadow run down every row
#: (normaldrawing_2 page 1 had no white row at all until they were left out).
EDGE_MARGIN = 0.04
#: A part's piece of the page holds at least this share of the page's height in ink: a lone line of text is not a part
#: (④'s header alone was 3 %; ⑤, two lines of text describing a pipe, 4.7 %).
MIN_PART = 0.04
#: More white bands than this and the page is not split (the cuts are chosen by trying every combination).
MAX_BANDS = 14


def _inked_rows(gray, y0: int = 0, y1: int | None = None):
    h, w = gray.shape[:2]
    m = int(EDGE_MARGIN * w)
    ink = (gray[y0:y1 if y1 is not None else h, m:w - m] < INK_LEVEL).astype("uint8")
    if cv2 is not None:
        ink = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((2, 2), "uint8"))     # specks of a photo
    return ink.sum(axis=1) > max(2, WHITE_ROW_INK * ink.shape[1])


def white_bands(gray) -> list[tuple[int, int]]:
    """``[(y0, y1)]`` runs of rows with (almost) no ink that lie between the page's first and last inked rows."""
    if gray is None or np is None:
        return []
    h = gray.shape[0]
    inked = _inked_rows(gray)
    rows = np.nonzero(inked)[0]
    if rows.size == 0:
        return []
    first, last = int(rows[0]), int(rows[-1])
    out, start = [], None
    for y in range(first, last + 1):
        if not inked[y]:
            start = y if start is None else start
        elif start is not None:
            if y - start >= MIN_BAND * h:
                out.append((start, y))
            start = None
    return out


def _inked_height(gray, y0: int, y1: int) -> int:
    """Rows from the first to the last inked row of ``gray[y0:y1]``."""
    rows = np.nonzero(_inked_rows(gray, y0, y1))[0]
    return int(rows[-1] - rows[0] + 1) if rows.size else 0


def cuts_between(gray, n_parts: int, bands: list[tuple[int, int]]) -> list[int] | None:
    """The ``n_parts - 1`` rows to cut at, or ``None``.

    Of every way to cut at ``n_parts - 1`` white bands, those leaving a piece without a part in it (``MIN_PART``)
    are refused, and of the rest the one through the most white is taken.

    LIMIT: a part's header line can still be cut off its drawing and left with the part above when the white under
    the header is wider than the white the right cut would use (the header then has company and passes
    ``MIN_PART``). Measured fine on normaldrawing_2; one reason this lane is off by default.
    """
    if gray is None or np is None or n_parts < 2 or len(bands) < n_parts - 1 or len(bands) > MAX_BANDS:
        return None
    h = int(gray.shape[0])
    best = None
    for chosen in combinations(sorted(bands), n_parts - 1):
        cuts = [(y0 + y1) // 2 for y0, y1 in chosen]
        edges = [0, *cuts, h]
        if any(_inked_height(gray, edges[i], edges[i + 1]) < MIN_PART * h for i in range(n_parts)):
            continue
        white = sum(y1 - y0 for y0, y1 in chosen)
        if best is None or white > best[0]:
            best = (white, cuts)
    return best[1] if best else None


_LABELS_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["parts"],
    "properties": {"parts": {"type": "array", "maxItems": 8, "items": {
        "type": "object", "additionalProperties": False, "required": ["number", "down"],
        "properties": {"number": {"type": "integer"}, "down": {"type": "number"}},
    }}},
}
_LABELS_PROMPT = (
    "This page of an order sheet or drawing may show several separate parts, each labelled with a circled number "
    "such as ①, ②, ③ (or (1), (2), (3)), usually at the start of a line of text above the part. List every such part "
    "label: its number, and how far down the page the label is (0 = top edge, 1 = bottom edge). If the parts are not "
    "labelled with numbers, reply with an empty list."
)


def stacked_parts_enabled() -> bool:
    """ON by default; ``FACTORY_STACKED_PARTS=0`` reads such a page whole.

    MEASURED 2026-11-26 on normaldrawing_2: the cuts were right on both pages (① | ②, ③ | ④ | ⑤), but the parts built
    from the crops came back worse than the whole page -- not because the crops read worse (they read the sizes
    better) but because of what came after: a misread Ø70 replaced ①'s traced outline with a disk, no lane could place
    holes on a plate with a cut corner, ③ took a garbled `1t` as its gauge and ④'s centred M8 had no lane. Each fixed;
    re-measured 2026-11-27, every corpus drawing, split on against split off: seven identical (KS-452's unnumbered
    stacked page is not split), and the hand sketch reads four parts instead of two -- ① and ③ exact, ④ with its M8,
    ② present and flagged for review (`outline_rebuilt`) where the whole page set it aside without a word.
    """
    from factory_kernel.switches import switch_on

    return switch_on("FACTORY_STACKED_PARTS", default=True)


def part_numbers(answer: dict | None) -> list[int]:
    """The part numbers the model read, top to bottom (by its rough positions: only the ORDER is used)."""
    labels = []
    for p in (answer or {}).get("parts") or []:
        try:
            n, d = int(p.get("number")), float(p.get("down"))
        except (TypeError, ValueError, AttributeError):
            continue
        if 0.0 <= d <= 1.0 and n > 0:
            labels.append((d, n))
    return [n for _d, n in sorted(labels)]


async def numbered_stacked_parts(png: Path) -> tuple[list[tuple[float, float]], str]:
    """``([(top share, bottom share)], why)``: one band of the page per numbered part, top to bottom, or ``[]``."""
    import bend_look as BL

    gray = _gray(png)
    if gray is None:
        return [], "the page could not be read"
    numbers = part_numbers(await BL._ask_json(png, _LABELS_PROMPT, _LABELS_SCHEMA, "part_labels", 200))
    if len(numbers) < 2 or len(set(numbers)) != len(numbers):
        return [], f"numbered parts {numbers} on the page"
    h = int(gray.shape[0])
    cuts = cuts_between(gray, len(numbers), white_bands(gray))
    if cuts is None:
        return [], f"parts {numbers}: no way to cut the page into that many pieces with a part in each"
    edges = [0, *cuts, h]
    return [(edges[i] / h, edges[i + 1] / h) for i in range(len(edges) - 1)], f"parts {numbers} cut at rows {cuts}"
