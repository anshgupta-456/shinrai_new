"""What EVERY page of the document said, and whether the model accounts for it.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

WHY. A multi-page RFQ is read page by page, but only ONE page is modelled: pages that
state different overalls are different parts, and handing the extractor all of them at
once produced a fragmented solid (measured 2026-09-07, easy_drawing_1 at 51.7 % error).
That narrowing is correct — and it is also how a page disappears. Once the pipeline
picks page 2 of 9, nothing downstream says what the other eight contained, so a second
drawing, a revision note or a bend table on page 5 is not "rejected", it is *invisible*.

This module is the record. It says, for every page: what was read off it, whether it
looks like a drawing, and whether the modelled part accounts for it. A page the operator
can see was read and set aside is a decision; a page nobody mentions is a silent loss —
the failure class this pipeline keeps repeating.

It reads TEXT only and owns no geometry. Nothing here changes the IR; it is evidence
about coverage, and it is deliberately cheap so it can run on every job.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from factory_kernel.document_context import score_page_for_drawing
from factory_kernel.hole_pattern import parse_hole_pattern
from factory_kernel.merge import parse_ocr_dimensions

#: Below this a page carries no readable text at all — a blank, a photo, or a page the
#: OCR lane never reached. It is reported as unread rather than as "not a drawing",
#: because those are different problems with different fixes.
MIN_READ_CHARS = 20
#: `score_page_for_drawing` is tuned so a cover letter scores low and a sheet with
#: dimensions, 図番/尺度 etc. scores high. 4.0 is the same threshold the PixelRAG page
#: selector uses (FACTORY_PIXELRAG_VISION_SCORE_MIN), kept in step on purpose.
DRAWING_SCORE_MIN = 4.0


@dataclass
class PageRead:
    """One page's reading. Plain data — it travels into the trace and the job record."""

    page: int
    chars: int = 0
    drawing_score: float = 0.0
    linear_dims: int = 0
    diameters: int = 0
    hole_callout_count: int = 0
    kind: str = "unread"          # unread | drawing | document
    #: WHO decided `kind` — `text` (the OCR score) or `looked` (a model saw the page).
    #: A rescued page and a page the text could read are different facts about a
    #: document, and the operator record has to keep them apart.
    kind_source: str = "text"
    #: How many separate parts the model that LOOKED at this page says are drawn on it,
    #: or ``None`` when nothing looked. RECORDED, not acted on: the splitter is
    #: `detect_parts_on_page`, which measures ink. Kept because the two can disagree and
    #: a wrong split is unrecoverable -- every downstream lane reads the crop, so the
    #: model never sees the whole sheet again and cannot say "that was one part".
    parts_drawn: int | None = None
    selected_for_model: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "page": self.page,
            "chars": self.chars,
            "drawing_score": round(self.drawing_score, 2),
            "linear_dims": self.linear_dims,
            "diameters": self.diameters,
            "hole_callout_count": self.hole_callout_count,
            "kind": self.kind,
            "kind_source": self.kind_source,
            "parts_drawn": self.parts_drawn,
            "selected_for_model": self.selected_for_model,
        }


@dataclass
class PageReport:
    pages: list[PageRead] = field(default_factory=list)
    findings: list[str] = field(default_factory=list)

    @property
    def drawing_pages(self) -> list[int]:
        return [p.page for p in self.pages if p.kind == "drawing"]

    @property
    def unread_pages(self) -> list[int]:
        return [p.page for p in self.pages if p.kind == "unread"]

    def to_dict(self) -> dict[str, Any]:
        return {
            "pages": [p.to_dict() for p in self.pages],
            "page_count": len(self.pages),
            "drawing_pages": self.drawing_pages,
            "unread_pages": self.unread_pages,
            "findings": list(self.findings),
        }


def read_pages(
    page_texts: list[str],
    *,
    selected_page: int | None = None,
    looked: dict[int, bool | None] | None = None,
    parts_drawn: dict[int, int | None] | None = None,
) -> PageReport:
    """Classify every page. ``selected_page`` is 1-based, or ``None`` if not narrowed."""
    report = PageReport()
    for index, text in enumerate(page_texts or []):
        page_no = index + 1
        body = (text or "").strip()
        entry = PageRead(page=page_no, chars=len(body))
        entry.parts_drawn = (parts_drawn or {}).get(page_no)
        if len(body) < MIN_READ_CHARS:
            entry.kind = "unread"
        else:
            dims = parse_ocr_dimensions(body)
            entry.linear_dims = sum(1 for d in dims if d.kind == "linear")
            entry.diameters = sum(1 for d in dims if d.kind == "diameter")
            entry.hole_callout_count = parse_hole_pattern(body).count
            entry.drawing_score = score_page_for_drawing(body)
            entry.kind = (
                "drawing" if entry.drawing_score >= DRAWING_SCORE_MIN else "document"
            )
        # A PAGE THE TEXT CANNOT READ IS STILL LOOKED AT. `score_page_for_drawing` scores
        # PaddleOCR's text, and on a bad fax that text is not the page: MH returns 217
        # characters of garbage, scores 0.0, is filed `document`, and NO GEOMETRY IS EVER
        # BUILT for it — which is why it swings 0.0-1.0 and has never produced a hole.
        #
        # UPGRADE ONLY, because the costs are not symmetric — the same reasoning
        # `form_without_drawing_geometry` carries. Calling a drawing a document DISCARDS
        # THE PART; calling a cover sheet a drawing costs one wasted extraction that the
        # later lanes find nothing in. So the model may rescue a page the text dismissed
        # and may never take one away, and an abstaining model (`None`) changes nothing.
        if entry.kind != "drawing" and (looked or {}).get(page_no) is True:
            entry.kind = "drawing"
            entry.kind_source = "looked"
        entry.selected_for_model = selected_page is not None and page_no == selected_page
        report.pages.append(entry)
    return report


def verify_report(report: PageReport) -> PageReport:
    """Attach findings. Every one of these is a page the operator would not otherwise
    hear about."""
    findings: list[str] = []
    if not report.pages:
        report.findings = ["page_report_empty"]
        return report

    if report.unread_pages:
        findings.append("pages_unread:" + ",".join(str(p) for p in report.unread_pages))

    drawings = report.drawing_pages
    modelled = [p.page for p in report.pages if p.selected_for_model]
    if drawings and modelled:
        left = [p for p in drawings if p not in modelled]
        if left:
            # The whole reason this module exists: these pages were read, judged to be
            # drawings, and then not modelled by anything.
            findings.append(
                "drawing_pages_not_modelled:" + ",".join(str(p) for p in left)
            )
    elif drawings and not modelled:
        findings.append("no_page_selected_for_model")
    if not drawings:
        findings.append("no_drawing_page_found")

    report.findings = findings
    return report


def build_page_report(
    page_texts: list[str],
    *,
    selected_page: int | None = None,
    looked: dict[int, bool | None] | None = None,
    parts_drawn: dict[int, int | None] | None = None,
) -> PageReport:
    """Read every page, then verify the set. The two steps the operator asked for.

    ``looked`` carries a model's verdict per page — see `read_pages` for why it may only
    ever turn a page INTO a drawing, never out of one.
    """
    return verify_report(
        read_pages(page_texts, selected_page=selected_page, looked=looked,
                   parts_drawn=parts_drawn)
    )
