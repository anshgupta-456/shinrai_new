"""A page of a fax is a part, unless the pages agree they are views of one.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

WHY. Everything downstream of extraction treats an IR as ONE part, and the extractor was
being handed every page of a document at once. On a multi-page RFQ that produces a part
built from two different parts' dimensions.

MEASURED 2026-09-07 through the product API, whole PDFs:

* `easy_drawing_1` is sheets 1/6 and 6/6 of a six-part quotation — an 80 x 80 flange and a
  72 x 54 flange. Fed both, the job came back `holes_off_plate` with a fragmented solid at
  51.7 % dimensional error. Fed either page ALONE, each reads exactly right.
* `normaldrawing_2` is five parts over two pages. Fed both, its gauge came back 2.0 where
  the pages state t1.6 and t3.2.

Per page the corpus scores 6 of 7 at 0.00 % on the envelope; through the API on whole
documents, 2 of 5. The difference is entirely this.

THE TEST IS THE DRAWING'S, NOT A PREFERENCE. Two pages that state the SAME overall
dimensions are two views of one part and belong together — a front view and a section, the
plan and the elevation. Two pages that state DIFFERENT overalls are different parts, and
nothing is gained by averaging them. So this compares what each page says its part
measures, and splits only when they disagree.

WHAT IT WILL NOT DO. Decide which of several genuinely different parts the customer wants.
It picks the page carrying the most drawing (`score_page_for_drawing`, tie broken by page
order), names the others, and leaves the choice open — the same shape as the multi-part
sheet branch, one level up.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Sequence

from .document_context import score_page_for_drawing

#: Two pages' overalls agree within this fraction — the same part, seen twice.
AGREE_TOL = 0.02
#: A number smaller than this is a feature, not a part's overall.
MIN_OVERALL_MM = 20.0
#: How many of a page's largest numbers stand for "what this page's part measures".
TOP_N = 3

_NUM = re.compile(r"(?<![\d.])(\d{1,5}(?:\.\d{1,2})?)(?![\d.])")


@dataclass(frozen=True)
class PageEntry:
    """One page of a document, and what it says its part measures."""

    page: int                       # 1-based
    score: float                    # how much drawing this page carries
    overalls: tuple[float, ...]     # its largest plausible dimensions, descending
    text: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "page": self.page,
            "score": round(self.score, 2),
            "overalls": [round(v, 2) for v in self.overalls],
        }


def _all_numbers(text: str) -> tuple[float, ...]:
    # Through the SHARED stripper, so "what digits are not geometry" is answered in one
    # place. Measured 2026-09-07: both of easy_drawing_1's sheets say `SUS304`, so 304 was
    # each page's largest number and the two pages "agreed" on a 304 mm part — which made
    # a six-part quotation look like one part drawn twice.
    from .merge import strip_commercial_tokens

    try:
        text = strip_commercial_tokens(text or "")
    except Exception:  # noqa: BLE001
        text = text or ""
    vals: set[float] = set()
    for m in _NUM.finditer(text or ""):
        try:
            v = float(m.group(1))
        except ValueError:
            continue
        if MIN_OVERALL_MM <= v <= 20_000:
            vals.add(v)
    return tuple(sorted(vals, reverse=True))


def _overalls(text: str) -> tuple[float, ...]:
    """The largest plausible dimensions on a page, for a caller with only one page."""
    return _all_numbers(text)[:TOP_N]


def _agree(a: Sequence[float], b: Sequence[float]) -> bool:
    """Do two pages state the same part's size?

    Their largest dimension is the part's overall on both, so comparing THAT is the test;
    comparing whole sets would call two pages different because one also dimensions a
    hole. Pages with nothing large enough to be an overall abstain by agreeing — an
    unreadable page is not evidence of a second part.
    """
    if not a or not b:
        return True
    return abs(a[0] - b[0]) <= AGREE_TOL * max(a[0], b[0])


def build_page_catalog(page_texts: Sequence[str]) -> list[PageEntry]:
    """One entry per page, with what it says its part measures. Never raises.

    A number on EVERY page is the letterhead, not the part. Measured 2026-09-07:
    easy_drawing_1's two sheets share a footer whose fax number the OCR returns as a bare
    `4729` — no `TEL` prefix to anchor a strip on, because the tokens come back split —
    so 4729 was the largest number on both pages and the sheets "agreed" on a 4729 mm
    part. The phone number, the order number and the date are common to the whole
    document by construction; the part's dimensions are not.

    Two pages of ONE part lose their shared dimensions to the same rule and come back
    with nothing to compare, which `_agree` reads as agreement — the right answer.
    """
    texts = list(page_texts or [])
    per_page = [set(_all_numbers(t or "")) for t in texts]
    common: set[float] = set()
    if len(per_page) >= 2:
        common = set.intersection(*per_page) if all(per_page) else set()
    out: list[PageEntry] = []
    for i, text in enumerate(texts):
        try:
            kept = sorted(per_page[i] - common, reverse=True)[:TOP_N]
            out.append(PageEntry(
                page=i + 1,
                score=float(score_page_for_drawing(text or "")),
                overalls=tuple(kept),
                text=text or "",
            ))
        except Exception:  # noqa: BLE001
            out.append(PageEntry(page=i + 1, score=0.0, overalls=(), text=text or ""))
    return out


def extents_agree(a: Sequence[float] | None, b: Sequence[float] | None) -> bool:
    """Do two pages' READ extents describe the same part? A page nobody could read
    abstains rather than voting for a second part."""
    if not a or not b:
        return True
    pa, pb = sorted(a, reverse=True), sorted(b, reverse=True)
    n = min(len(pa), len(pb))
    return all(
        abs(pa[i] - pb[i]) <= AGREE_TOL * max(pa[i], pb[i], 1e-9) for i in range(n)
    )


def pages_are_one_part(
    catalog: Sequence[PageEntry],
    extents: Sequence[Sequence[float] | None] | None = None,
) -> bool:
    """Are these pages views of ONE part?

    ``extents`` is each page's overall size as a READER returned it, and it is the
    answer when supplied. Text statistics cannot do this job: a letterhead number is
    common to every page exactly as a shared overall is, so dropping what the pages have
    in common removes a two-view part's own dimensions along with the fax number, and
    keeping it lets the fax number decide. Measured 2026-09-07 on easy_drawing_1, both
    ways were wrong — the first called two different flanges one part, the second called
    a plan and its section two parts.

    Without extents this falls back to the text comparison, which is honest about being
    a heuristic: it errs toward ONE part, so a document it cannot read stays whole.
    """
    if extents is not None:
        stated = [e for e in extents if e]
        if len(stated) < 2:
            return True
        return all(extents_agree(stated[0], e) for e in stated[1:])
    stated = [p for p in catalog if p.overalls]
    if len(stated) < 2:
        return True
    first = stated[0].overalls
    return all(_agree(first, p.overalls) for p in stated[1:])


def choose_page(catalog: Sequence[PageEntry]) -> PageEntry | None:
    """The page to model: the one carrying the most drawing, earliest on a tie.

    Not "the largest part" — that is the rule for parts drawn side by side on ONE sheet,
    where size says which is the sheet's subject. Across pages the document's own order
    says it, and a cover sheet loses on score rather than on size.
    """
    if not catalog:
        return None
    return max(catalog, key=lambda p: (p.score, -p.page))
