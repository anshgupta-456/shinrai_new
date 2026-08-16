"""make_scanned_pdfs.py — build the OCR test corpus: multi-page, IMAGE-ONLY
(scanned-style) PDFs that FORCE the SHINRAI ingest OCR lane to fire.
Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Why this exists
---------------
The stock evaluation framework excludes OCR "by design". This module closes
that gap for the CORPORATE eval: it produces big (20-30 page) PDFs whose pages
are rasterized images with NO embedded text layer. When ingested, the sidecar's
density gate (< ~50 chars/page of extractable text) routes them through OCR
(PaddleOCR / the BE hybrid OCR lane), so the eval measures the REAL scanned-doc
path end-to-end (OCR -> chunk -> embed -> retrieve -> answer).

Two sources (config: datasets.scanned_docs.source):
  * synthetic  — image-only multi-page PDFs that force OCR. Style controlled by
                 datasets.scanned_docs.synthetic_style:
                   corporate_report — sales/finance reports with tables, charts,
                                      KPI blocks, and narrative (default).
                   gutenberg        — legacy plain-text book pages + occasional chart.
  * custom     — REAL scanned PDFs the user drops into
                 datasets_fb/scanned_docs/source/. Born-digital PDFs are
                 rasterized to image-only (needs pypdfium2); already-scanned PDFs
                 are used as-is.

Output: datasets_fb/scanned_docs/documents/<doc_id>.pdf  (the ingest inputs)

This script is a pure local file producer — it makes NO calls to SHINRAI.

Run:  python evaluation/scripts/make_scanned_pdfs.py [--force]
"""
from __future__ import annotations

import argparse
import io
import random
import re
import sys
import textwrap
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from utils import Config, load_config, setup_logging

# Pillow is required for rasterization. matplotlib (already a framework dep)
# supplies both a scalable TrueType font and the embedded figures.
try:
    from PIL import Image, ImageDraw, ImageFont  # type: ignore
except Exception as exc:  # noqa: BLE001
    print(f"make_scanned_pdfs needs Pillow: pip install Pillow ({exc})", file=sys.stderr)
    raise

_BUNDLED_TEXT = (
    "SHINRAI CORPORATE KNOWLEDGE BASE — SCANNED DOCUMENT OCR EVALUATION FIXTURE. "
    "This page is a rasterized image with no embedded text layer, so the ingestion "
    "pipeline must recognize the characters optically. The quarterly operations "
    "review recorded a fiscal year revenue of 12,345 million yen, a gross margin of "
    "41 percent, and headcount of 1,290 employees across four regional offices. "
    "The board approved a capital expenditure budget of 2,600 million yen for the "
    "next period, prioritizing on-premises infrastructure and document automation. "
    "Risk management flagged supply concentration and currency exposure as the two "
    "principal factors requiring quarterly monitoring by the audit committee. "
)


# ─────────────────────────── font + text helpers ────────────────────────────
def _font(size: int) -> Any:
    """A scalable TrueType font. Uses matplotlib's bundled DejaVuSans so we add
    no new dependency; falls back to PIL's bitmap default if unavailable."""
    try:
        from matplotlib import font_manager  # type: ignore

        path = font_manager.findfont(
            font_manager.FontProperties(family="DejaVu Sans"), fallback_to_default=True
        )
        return ImageFont.truetype(path, size)
    except Exception:  # noqa: BLE001
        return ImageFont.load_default()


def _fetch_gutenberg(ids: list[int], cache: Path, log) -> list[str]:
    """Download a few Project Gutenberg plain-text books (public domain). Cached
    on disk; any failure is non-fatal (we just use fewer / bundled text)."""
    import requests

    cache.mkdir(parents=True, exist_ok=True)
    texts: list[str] = []
    for gid in ids:
        dst = cache / f"pg{gid}.txt"
        if dst.exists():
            texts.append(dst.read_text(encoding="utf-8", errors="ignore"))
            continue
        for url in (
            f"https://www.gutenberg.org/files/{gid}/{gid}-0.txt",
            f"https://www.gutenberg.org/cache/epub/{gid}/pg{gid}.txt",
        ):
            try:
                r = requests.get(url, timeout=30)
                if r.ok and len(r.text) > 2000:
                    dst.write_text(r.text, encoding="utf-8")
                    texts.append(r.text)
                    log.info("  fetched Gutenberg %s (%d chars)", gid, len(r.text))
                    break
            except Exception as exc:  # noqa: BLE001
                log.debug("  gutenberg %s %s failed: %s", gid, url, exc)
    if not texts:
        log.warning("no Gutenberg text available — using bundled sample text")
        texts = [_BUNDLED_TEXT * 40]
    return texts


def _clean(text: str) -> list[str]:
    """Strip Gutenberg header/footer boilerplate and normalize to paragraphs."""
    start = re.search(r"\*\*\* START OF.*?\*\*\*", text, re.DOTALL)
    end = re.search(r"\*\*\* END OF", text)
    body = text[start.end() : end.start()] if (start and end) else text
    paras = [re.sub(r"\s+", " ", p).strip() for p in re.split(r"\n\s*\n", body)]
    return [p for p in paras if len(p) > 60]


# ─────────────────────────── figure (image) helper ──────────────────────────
def _figure_png(seed: int) -> bytes | None:
    """A small bar chart as PNG bytes (an embedded 'image' on the page, so the
    corpus genuinely mixes text + figures like real scanned reports)."""
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        rng = [(seed * 7 + i * 13) % 90 + 10 for i in range(6)]
        fig, ax = plt.subplots(figsize=(4.2, 2.4), dpi=150)
        ax.bar([f"Q{i+1}" for i in range(6)], rng, color="#3b4a8c")
        ax.set_title(f"Figure {seed}: quarterly index", fontsize=9)
        ax.tick_params(labelsize=7)
        buf = io.BytesIO()
        fig.tight_layout()
        fig.savefig(buf, format="png")
        plt.close(fig)
        return buf.getvalue()
    except Exception:  # noqa: BLE001
        return None


# ───────────────────── corporate / finance report corpus ─────────────────────
_COMPANIES = (
    "Northwind Trading Co.", "Contoso Manufacturing Ltd.", "Fabrikam Industries Inc.",
    "Adventure Works Global", "Tailspin Toys Corporation", "Wide World Importers",
    "Litware Inc.", "Proseware Systems", "Margie's Travel Group", "Blue Yonder Airlines",
    "Fourth Coffee Roasters", "Southridge Video", "Relecloud Holdings", "Alpine Ski House",
    "Trey Research", "Woodgrove Bank", "Humongous Insurance", "VanArsdel Ltd.",
    "Graphic Design Institute", "The Phone Company",
)
_REPORT_KINDS = (
    "Quarterly Sales Report", "Annual Financial Statement", "Operations Review",
    "Investor Relations Pack", "Management Discussion & Analysis", "Segment Performance Review",
)
_QUARTERS = ("Q1", "Q2", "Q3", "Q4")


# ───────────────────────── document identity (W0.1) ──────────────────────────
# THE eval questions anchor on (company, fiscal year, quarter). That triple MUST
# therefore be unique per document, or a question has several equally-correct
# answers and answer-accuracy is capped far below 100% no matter how good the
# system is.
#
# The pre-2026-08-13 derivation was:
#     company = _COMPANIES[doc_idx % 20]; fy = 2022 + (doc_idx % 4)
# Because 20 % 4 == 0, every recurrence of a company landed on the SAME fy AND
# quarter — with 100 documents over 20 companies that is 5 indistinguishable
# documents per key, each carrying independently random financials. A perfect
# retriever + perfect reader scored ~20%. See docs/CORPORATE-RAG-V2-PIPELINE.md
# §W0.1 and docs/evaluation/RAG-GAP-AUDIT-2026-08-13.md §A1.
#
# The fix: the period advances once per full pass through the company list, so a
# company recurs only in a different fiscal year.
@dataclass(frozen=True)
class CorpIdentity:
    """One document's identity. Derived from ``doc_idx`` alone, so the text and
    scanned corpora agree document-for-document."""

    doc_idx: int
    company: str
    report_kind: str
    fy: int
    quarter: str

    @property
    def key(self) -> tuple[str, int, str]:
        """The tuple eval questions anchor on. MUST be unique across the corpus."""
        return (self.company, self.fy, self.quarter)

    @property
    def line(self) -> str:
        """The running-header / footer identity stamp.

        ASCII hyphens on purpose: this line is the retrieval anchor repeated on
        every page and it has to survive OCR cleanly, which em dashes and
        middots do not.
        """
        return f"{self.company} - {self.report_kind} - FY{self.fy} {self.quarter}"


def _corp_identity(doc_idx: int) -> CorpIdentity:
    """Deterministic identity for document ``doc_idx``.

    ``cycle`` increments only after every company has been used once, so
    ``(company, fy)`` — and therefore ``(company, fy, quarter)`` — is unique.
    """
    cycle = doc_idx // len(_COMPANIES)
    return CorpIdentity(
        doc_idx=doc_idx,
        company=_COMPANIES[doc_idx % len(_COMPANIES)],
        report_kind=_REPORT_KINDS[doc_idx % len(_REPORT_KINDS)],
        fy=2022 + cycle,
        quarter=_QUARTERS[cycle % len(_QUARTERS)],
    )


def assert_identity_unique(n_docs: int) -> None:
    """Fail the build if two documents share an identity key.

    Asserted rather than assumed: this property is the difference between a
    benchmark that can score 100% and one capped at ~20%, and it is silently
    broken by any change to the company list length or the period derivation.
    """
    seen: dict[tuple[str, int, str], int] = {}
    for d_idx in range(n_docs):
        ident = _corp_identity(d_idx)
        prior = seen.get(ident.key)
        if prior is not None:
            raise AssertionError(
                f"eval corpus identity collision: documents {prior} and {d_idx} both "
                f"resolve to {ident.key}. A question anchored on (company, FY, quarter) "
                "would have two equally-correct answers — fix the derivation in "
                "_corp_identity() before building."
            )
        seen[ident.key] = d_idx


def _corp_rng(doc_idx: int) -> random.Random:
    return random.Random(1899 + doc_idx * 7919)


def _fmt_millions(n: float) -> str:
    return f"{n:,.1f}"


def _fmt_pct(n: float) -> str:
    return f"{n:.1f}%"


def _chart_png(kind: str, seed: int, title: str, labels: list[str] | None = None) -> bytes | None:
    """Bar, line, or pie chart as PNG bytes for report pages."""
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        rng = random.Random(seed)
        n = len(labels) if labels else 6
        labels = labels or [f"Q{i + 1}" for i in range(n)]
        values = [rng.randint(45, 120) + i * 7 for i in range(n)]
        colors = ["#1f4e79", "#2e75b6", "#5b9bd5", "#ed7d31", "#70ad47", "#ffc000"][:n]

        if kind == "line":
            fig, ax = plt.subplots(figsize=(5.6, 2.8), dpi=150)
            ax.plot(labels, values, marker="o", color="#1f4e79", linewidth=2)
            ax.fill_between(range(n), values, alpha=0.12, color="#2e75b6")
        elif kind == "pie":
            fig, ax = plt.subplots(figsize=(3.8, 3.8), dpi=150)
            ax.pie(values, labels=labels, autopct="%1.0f%%", colors=colors, textprops={"fontsize": 7})
        else:
            fig, ax = plt.subplots(figsize=(5.6, 2.8), dpi=150)
            ax.bar(labels, values, color=colors)
        ax.set_title(title, fontsize=9, pad=8)
        ax.tick_params(labelsize=7)
        if kind != "pie":
            ax.grid(axis="y", alpha=0.25)
        buf = io.BytesIO()
        fig.tight_layout()
        fig.savefig(buf, format="png")
        plt.close(fig)
        return buf.getvalue()
    except Exception:  # noqa: BLE001
        return None


def _page_geometry(dpi: int) -> tuple[int, int, int]:
    """(width, height, margin) in px for an A4 page at ``dpi``."""
    return int(8.27 * dpi), int(11.69 * dpi), int(0.75 * dpi)


def _page_canvas(dpi: int) -> tuple["Image.Image", ImageDraw.ImageDraw, int, int, int]:
    w, h, margin = _page_geometry(dpi)
    img = Image.new("RGB", (w, h), "white")
    return img, ImageDraw.Draw(img), w, h, margin


def _footer(d: Any, page_no: int, total: int, ident_line: str, dpi: int, w: int, h: int, margin: int) -> None:
    """Page footer. Carries the FULL identity line (company + kind + FY + quarter),
    not just the company — every page must be independently identifiable."""
    small = _font(int(dpi * 0.09))
    d.line([(margin, h - margin), (w - margin, h - margin)], fill="#888888", width=1)
    d.text((margin, h - int(margin * 0.85)), ident_line, fill="#555555", font=small)
    d.text((w - margin - int(dpi * 1.4), h - int(margin * 0.85)), f"Page {page_no} of {total}", fill="#555555", font=small)


def _running_header(d: Any, ident: CorpIdentity, dpi: int, w: int, margin: int) -> None:
    """Running header on every body page (W0.1b).

    Real financial reports carry one. Without it only the cover page mentions the
    company, so every chunk that actually holds a number is lexically and
    semantically anonymous — a company-named query can only match the cover,
    which contains none of the data being asked for. Drawn above the content
    origin, so page layout below is unchanged.
    """
    d.text((margin, int(margin * 0.45)), ident.line, fill="#555555", font=_font(int(dpi * 0.095)))
    d.line([(margin, int(margin * 0.74)), (w - margin, int(margin * 0.74))], fill="#cccccc", width=1)


def _draw_table(
    d: Any,
    x: int,
    y: int,
    col_widths: list[int],
    rows: list[list[str]],
    dpi: int,
    header: bool = True,
) -> int:
    """Draw a grid table; return y after the table."""
    cell_font = _font(int(dpi * 0.11))
    head_font = _font(int(dpi * 0.115))
    row_h = int(dpi * 0.28)
    total_w = sum(col_widths)
    cy = y
    for r_idx, row in enumerate(rows):
        cx = x
        is_head = header and r_idx == 0
        font = head_font if is_head else cell_font
        fill_bg = "#d9e2f3" if is_head else "white"
        d.rectangle([x, cy, x + total_w, cy + row_h], outline="#404040", fill=fill_bg)
        for col_idx, (cell, cw) in enumerate(zip(row, col_widths)):
            text = str(cell)[:48]
            d.text((cx + int(dpi * 0.06), cy + int(dpi * 0.05)), text, fill="black", font=font)
            if col_idx < len(col_widths) - 1:
                d.line([(cx + cw, cy), (cx + cw, cy + row_h)], fill="#404040")
            cx += cw
        cy += row_h
    return cy


def _draw_paragraphs(
    d: Any,
    x: int,
    y: int,
    width: int,
    paragraphs: list[str],
    dpi: int,
    max_y: int,
) -> int:
    body = _font(int(dpi * 0.12))
    line_h = int(dpi * 0.20)
    cols = max(30, width // int(dpi * 0.11))
    cy = y
    for para in paragraphs:
        for line in textwrap.wrap(para, cols):
            if cy + line_h > max_y:
                return cy
            d.text((x, cy), line, fill="black", font=body)
            cy += line_h
        cy += int(dpi * 0.08)
    return cy


def _paste_chart(img: "Image.Image", png: bytes | None, x: int, y: int, max_w: int) -> int:
    if not png:
        return y
    try:
        fig = Image.open(io.BytesIO(png)).convert("RGB")
        ratio = max_w / fig.width
        nh = int(fig.height * ratio)
        fig = fig.resize((max_w, nh), Image.Resampling.LANCZOS)
        img.paste(fig, (x, y))
        return y + nh
    except Exception:  # noqa: BLE001
        return y


def _corp_financials(rng: random.Random) -> dict[str, float]:
    revenue = rng.uniform(820, 4200)
    cogs = revenue * rng.uniform(0.52, 0.68)
    gross = revenue - cogs
    opex = gross * rng.uniform(0.35, 0.55)
    ebitda = gross - opex
    net = ebitda * rng.uniform(0.62, 0.78)
    return {
        "revenue": revenue, "cogs": cogs, "gross": gross, "opex": opex,
        "ebitda": ebitda, "net": net,
        "margin": 100 * gross / revenue,
        "headcount": rng.randint(420, 8900),
        "capex": rng.uniform(40, 380),
    }


def _corp_page_cover(ident: CorpIdentity, dpi: int, page_no: int, total: int) -> "Image.Image":
    img, d, w, h, margin = _page_canvas(dpi)
    title_font = _font(int(dpi * 0.32))
    sub_font = _font(int(dpi * 0.16))
    meta_font = _font(int(dpi * 0.12))
    d.rectangle([margin, margin, w - margin, h - margin], outline="#1f4e79", width=3)
    d.text((margin + int(dpi * 0.3), int(h * 0.28)), ident.company, fill="#1f4e79", font=title_font)
    d.text((margin + int(dpi * 0.3), int(h * 0.38)), ident.report_kind, fill="black", font=sub_font)
    d.text((margin + int(dpi * 0.3), int(h * 0.46)), f"Fiscal Year {ident.fy} - {ident.quarter}", fill="#333333", font=meta_font)
    d.text((margin + int(dpi * 0.3), int(h * 0.54)), "CONFIDENTIAL - INTERNAL DISTRIBUTION ONLY", fill="#a00000", font=meta_font)
    d.text((margin + int(dpi * 0.3), int(h * 0.62)), "Prepared by Corporate Finance - Scanned archive copy", fill="#555555", font=_font(int(dpi * 0.10)))
    _footer(d, page_no, total, ident.line, dpi, w, h, margin)
    return img


def _corp_page_toc(ident: CorpIdentity, sections: list[str], dpi: int, page_no: int, total: int) -> "Image.Image":
    img, d, w, h, margin = _page_canvas(dpi)
    _running_header(d, ident, dpi, w, margin)
    d.text((margin, margin), "Table of Contents", fill="#1f4e79", font=_font(int(dpi * 0.20)))
    y = margin + int(dpi * 0.35)
    body = _font(int(dpi * 0.12))
    for i, sec in enumerate(sections, 1):
        d.text((margin, y), f"{i}. {sec}", fill="black", font=body)
        d.line([(margin + int(dpi * 0.4), y + int(dpi * 0.18)), (w - margin, y + int(dpi * 0.18))], fill="#cccccc")
        d.text((w - margin - int(dpi * 0.35), y), str(i + 1), fill="#333333", font=body)
        y += int(dpi * 0.28)
    _footer(d, page_no, total, ident.line, dpi, w, h, margin)
    return img


def _corp_body_page(
    slot: int,
    ident: CorpIdentity,
    fin: dict[str, float],
    rng: random.Random,
    dpi: int,
    seed_base: int,
) -> "Image.Image":
    """One body page for ``slot``, WITHOUT the footer.

    The footer carries the page number, which differs between occurrences of the
    same slot, so it is stamped by the caller onto a copy. Chart seeds key off
    ``slot`` rather than the page number for the same reason: a slot must render
    IDENTICALLY wherever it recurs (W0.1c) — otherwise one document states three
    different revenue trends and no retriever can be expected to choose.
    """
    img, d, w, h, margin = _page_canvas(dpi)
    _running_header(d, ident, dpi, w, margin)
    head = _font(int(dpi * 0.17))
    sub = _font(int(dpi * 0.13))
    content_w = w - 2 * margin
    y = margin
    company, fy, quarter = ident.company, ident.fy, ident.quarter
    regions = ["Americas", "EMEA", "APAC", "Japan"]
    products = ["Enterprise", "Mid-Market", "Public Sector", "Partner"]
    seed = seed_base + slot

    if slot == 0:
        d.text((margin, y), "Executive Summary", fill="#1f4e79", font=head)
        y += int(dpi * 0.28)
        paras = [
            f"{company} reported consolidated revenue of {_fmt_millions(fin['revenue'])} million "
            f"for {quarter} FY{fy}, representing year-over-year growth driven by enterprise renewals "
            f"and expansion in APAC.",
            f"Gross margin improved to {_fmt_pct(fin['margin'])} while operating expenses remained "
            f"disciplined. Net income reached {_fmt_millions(fin['net'])} million.",
            f"Headcount stood at {fin['headcount']:,} employees across four regional hubs. "
            "Management reaffirmed full-year guidance and highlighted supply-chain normalization.",
        ]
        y = _draw_paragraphs(d, margin, y, content_w, paras, dpi, h - margin - int(dpi * 0.5))

    elif slot == 1:
        d.text((margin, y), "Financial Highlights (USD millions)", fill="#1f4e79", font=head)
        y += int(dpi * 0.30)
        cw = [int(content_w * 0.45), int(content_w * 0.27), int(content_w * 0.28)]
        rows = [
            ["Line Item", f"{quarter} FY{fy}", "Prior Year"],
            ["Net Revenue", _fmt_millions(fin["revenue"]), _fmt_millions(fin["revenue"] * 0.91)],
            ["Cost of Revenue", _fmt_millions(fin["cogs"]), _fmt_millions(fin["cogs"] * 0.93)],
            ["Gross Profit", _fmt_millions(fin["gross"]), _fmt_millions(fin["gross"] * 0.89)],
            ["Operating Expenses", _fmt_millions(fin["opex"]), _fmt_millions(fin["opex"] * 0.95)],
            ["EBITDA", _fmt_millions(fin["ebitda"]), _fmt_millions(fin["ebitda"] * 0.88)],
            ["Net Income", _fmt_millions(fin["net"]), _fmt_millions(fin["net"] * 0.86)],
        ]
        y = _draw_table(d, margin, y, cw, rows, dpi) + int(dpi * 0.15)
        d.text((margin, y), "Note: Figures are unaudited management estimates.", fill="#555555", font=_font(int(dpi * 0.09)))

    elif slot == 2:
        d.text((margin, y), "Quarterly Revenue Trend", fill="#1f4e79", font=head)
        y += int(dpi * 0.25)
        # Explicit 4 labels: _chart_png defaults to SIX bars when labels are omitted,
        # which rendered a "Quarterly Revenue Trend" chart running Q1..Q6.
        png = _chart_png("bar", seed, f"Revenue by Quarter - {company}", ["Q1", "Q2", "Q3", "Q4"])
        y = _paste_chart(img, png, margin, y, content_w) + int(dpi * 0.12)
        d.text((margin, y), "Figure 1: Consolidated revenue shows seasonal uplift in Q4.", fill="#333333", font=sub)

    elif slot == 3:
        d.text((margin, y), "Sales by Region", fill="#1f4e79", font=head)
        y += int(dpi * 0.28)
        cw = [int(content_w * 0.28), int(content_w * 0.24), int(content_w * 0.24), int(content_w * 0.24)]
        rows = [["Region", "Revenue", "YoY %", "Share"]]
        shares = [rng.uniform(18, 35) for _ in regions]
        total_share = sum(shares)
        for reg, sh in zip(regions, shares):
            rev = fin["revenue"] * sh / total_share
            rows.append([reg, _fmt_millions(rev), _fmt_pct(rng.uniform(-2, 14)), _fmt_pct(100 * sh / total_share)])
        _draw_table(d, margin, y, cw, rows, dpi)

    elif slot == 4:
        d.text((margin, y), "Revenue Mix by Segment", fill="#1f4e79", font=head)
        y += int(dpi * 0.22)
        left_w = int(content_w * 0.48)
        png = _chart_png("pie", seed, "Segment Mix", products)
        _paste_chart(img, png, margin, y, left_w)
        rx = margin + left_w + int(dpi * 0.2)
        paras = [
            "Enterprise remained the largest segment despite elongated sales cycles.",
            "Public Sector bookings recovered after budget releases in EMEA.",
        ]
        _draw_paragraphs(d, rx, y, content_w - left_w - int(dpi * 0.2), paras, dpi, h - margin)

    elif slot == 5:
        d.text((margin, y), "Product Line Performance", fill="#1f4e79", font=head)
        y += int(dpi * 0.28)
        cw = [int(content_w * 0.34), int(content_w * 0.22), int(content_w * 0.22), int(content_w * 0.22)]
        rows = [["Product Line", "Units", "Revenue", "GM%"]]
        for prod in products:
            rows.append([
                prod,
                f"{rng.randint(1200, 9800):,}",
                _fmt_millions(rng.uniform(40, fin["revenue"] * 0.35)),
                _fmt_pct(rng.uniform(28, 62)),
            ])
        _draw_table(d, margin, y, cw, rows, dpi)

    elif slot == 6:
        d.text((margin, y), "Operating Expense Detail", fill="#1f4e79", font=head)
        y += int(dpi * 0.28)
        cw = [int(content_w * 0.5), int(content_w * 0.25), int(content_w * 0.25)]
        rows = [
            ["Category", f"{quarter} FY{fy}", "% of Revenue"],
            ["Sales & Marketing", _fmt_millions(fin["opex"] * 0.38), _fmt_pct(100 * fin["opex"] * 0.38 / fin["revenue"])],
            ["Research & Development", _fmt_millions(fin["opex"] * 0.27), _fmt_pct(100 * fin["opex"] * 0.27 / fin["revenue"])],
            ["General & Administrative", _fmt_millions(fin["opex"] * 0.35), _fmt_pct(100 * fin["opex"] * 0.35 / fin["revenue"])],
            ["Total OpEx", _fmt_millions(fin["opex"]), _fmt_pct(100 * fin["opex"] / fin["revenue"])],
        ]
        y = _draw_table(d, margin, y, cw, rows, dpi) + int(dpi * 0.2)
        png = _chart_png("line", seed, "OpEx Trend (indexed)")
        _paste_chart(img, png, margin, y, content_w)

    elif slot == 7:
        d.text((margin, y), "Balance Sheet Summary", fill="#1f4e79", font=head)
        y += int(dpi * 0.28)
        assets = fin["revenue"] * rng.uniform(1.8, 2.6)
        cw = [int(content_w * 0.55), int(content_w * 0.45)]
        rows = [
            ["Assets", "USD millions"],
            ["Cash & Equivalents", _fmt_millions(assets * 0.18)],
            ["Accounts Receivable", _fmt_millions(assets * 0.22)],
            ["Inventory", _fmt_millions(assets * 0.14)],
            ["PP&E, net", _fmt_millions(assets * 0.31)],
            ["Total Assets", _fmt_millions(assets)],
            ["Liabilities & Equity", ""],
            ["Accounts Payable", _fmt_millions(assets * 0.12)],
            ["Long-term Debt", _fmt_millions(assets * 0.28)],
            ["Total Equity", _fmt_millions(assets * 0.42)],
        ]
        _draw_table(d, margin, y, cw, rows, dpi)

    elif slot == 8:
        d.text((margin, y), "Cash Flow Statement", fill="#1f4e79", font=head)
        y += int(dpi * 0.28)
        cw = [int(content_w * 0.55), int(content_w * 0.45)]
        cfo = fin["net"] * rng.uniform(1.1, 1.4)
        cfi = -fin["capex"]
        cff = -fin["net"] * rng.uniform(0.2, 0.5)
        rows = [
            ["Activity", "USD millions"],
            ["Cash from Operations", _fmt_millions(cfo)],
            ["Capital Expenditures", _fmt_millions(cfi)],
            ["Investing Cash Flow", _fmt_millions(cfi + rng.uniform(-20, 20))],
            ["Financing Cash Flow", _fmt_millions(cff)],
            ["Net Change in Cash", _fmt_millions(cfo + cfi + cff)],
        ]
        y = _draw_table(d, margin, y, cw, rows, dpi) + int(dpi * 0.15)
        paras = [f"Capex for the quarter totaled {_fmt_millions(fin['capex'])} million, primarily datacenter and automation."]
        _draw_paragraphs(d, margin, y, content_w, paras, dpi, h - margin)

    else:
        d.text((margin, y), "Management Commentary & Risk Factors", fill="#1f4e79", font=head)
        y += int(dpi * 0.28)
        paras = [
            "Foreign exchange volatility may affect reported results in Japan and EMEA.",
            f"The sales organization added {rng.randint(12, 85)} quota-carrying reps in {quarter}.",
            "Customer concentration risk: top-10 accounts represent "
            f"{_fmt_pct(rng.uniform(22, 38))} of trailing-twelve-month revenue.",
            "Management continues to invest in on-prem document automation and enterprise AI workloads.",
        ]
        y = _draw_paragraphs(d, margin, y, content_w, paras, dpi, h - margin - int(dpi * 2.8))
        png = _chart_png("bar", seed, "Pipeline Coverage (x quota)", ["Q+1", "Q+2", "Q+3", "Q+4"])
        _paste_chart(img, png, margin, min(y + int(dpi * 0.15), h - margin - int(dpi * 2.5)), content_w)

    return img


def _corp_report_pages(doc_idx: int, pages: int, dpi: int) -> list["Image.Image"]:
    """Build one multi-page corporate/finance report (image-only pages).

    Body pages are rendered ONCE per layout slot and reused, so a document can
    never state three different values for the same section (W0.1c). Only the
    footer — which carries the page number — is drawn per page.
    """
    rng = _corp_rng(doc_idx)
    ident = _corp_identity(doc_idx)
    fin = _corp_financials(rng)
    seed_base = doc_idx * 1000
    w, h, margin = _page_geometry(dpi)

    sections = [
        "Executive Summary", "Financial Highlights", "Revenue Analysis",
        "Sales by Region", "Product Segment Performance", "Operating Expenses",
        "Balance Sheet Summary", "Cash Flow Statement", "Capital Expenditure",
        "Customer & Pipeline Metrics", "Risk Factors", "Management Commentary",
        "Notes to Statements", "Segment Reporting", "Appendix",
    ]

    out: list[Image.Image] = []
    # Page 1 — cover
    out.append(_corp_page_cover(ident, dpi, 1, pages))

    # Page 2 — TOC
    if pages > 1:
        out.append(_corp_page_toc(ident, sections[: min(12, pages - 2)], dpi, 2, pages))

    body_cache: dict[int, "Image.Image"] = {}
    page_no = len(out) + 1
    while page_no <= pages:
        slot = (page_no - 3) % 10  # rotate layouts after cover+toc
        if slot not in body_cache:
            body_cache[slot] = _corp_body_page(slot, ident, fin, rng, dpi, seed_base)
        img = body_cache[slot].copy()
        _footer(ImageDraw.Draw(img), page_no, pages, ident.line, dpi, w, h, margin)
        out.append(img)
        page_no += 1

    return out[:pages]


def _build_corporate_reports(cfg: Config, docs_dir: Path, force: bool, log) -> int:
    n_docs = int(cfg.get("datasets.scanned_docs.n_documents", 6))
    pages = int(cfg.get("datasets.scanned_docs.pages_per_doc", 24))
    dpi = int(cfg.get("datasets.scanned_docs.dpi", 150))
    assert_identity_unique(n_docs)  # W0.1a — a collision makes answer accuracy unmeasurable
    built = 0
    for d_idx in range(n_docs):
        doc_id = f"corp_report_{d_idx + 1:03d}"
        out_pdf = docs_dir / f"{doc_id}.pdf"
        if out_pdf.exists() and not force:
            log.info("  ✓ %s exists (use --force to rebuild)", doc_id)
            built += 1
            continue
        page_imgs = _corp_report_pages(d_idx, pages, dpi)
        out_pdf.parent.mkdir(parents=True, exist_ok=True)
        page_imgs[0].save(
            out_pdf, save_all=True, append_images=page_imgs[1:], resolution=float(dpi)
        )
        log.info("  built %s — %d-page finance/sales report (%.1f MB)", doc_id, pages, out_pdf.stat().st_size / 1e6)
        built += 1
    return built


# ─────────────────────────── page rendering ─────────────────────────────────
def _render_page(
    lines: list[str], page_no: int, total: int, title: str, dpi: int, figure: bytes | None
) -> "Image.Image":
    """Render one white page image with a header, wrapped body text, optional
    figure, and a page footer — then it is saved WITHOUT a text layer."""
    w = int(8.27 * dpi)  # A4 width
    h = int(11.69 * dpi)  # A4 height
    img = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(img)
    margin = int(0.8 * dpi)
    body_font = _font(int(dpi * 0.15))
    head_font = _font(int(dpi * 0.19))
    small_font = _font(int(dpi * 0.10))

    d.text((margin, int(margin * 0.5)), title, fill="black", font=head_font)
    d.line([(margin, margin), (w - margin, margin)], fill="black", width=2)

    y = margin + int(dpi * 0.15)
    line_h = int(dpi * 0.24)
    for ln in lines:
        if y > h - margin - line_h:
            break
        d.text((margin, y), ln, fill="black", font=body_font)
        y += line_h

    if figure is not None and y < h - margin - int(dpi * 2.6):
        try:
            fig_img = Image.open(io.BytesIO(figure)).convert("RGB")
            img.paste(fig_img, (margin, y + int(dpi * 0.2)))
        except Exception:  # noqa: BLE001
            pass

    d.text((margin, h - int(margin * 0.7)), f"Page {page_no} of {total}", fill="black", font=small_font)
    return img


def _wrap(paras: list[str], start: int, cols: int, max_lines: int) -> tuple[list[str], int]:
    """Take paragraphs from `start` and wrap to `cols` columns until `max_lines`."""
    out: list[str] = []
    i = start
    while i < len(paras) and len(out) < max_lines:
        for seg in textwrap.wrap(paras[i], cols):
            out.append(seg)
            if len(out) >= max_lines:
                break
        out.append("")
        i += 1
    return out, i


def _build_synthetic(cfg: Config, docs_dir: Path, force: bool, log) -> int:
    n_docs = int(cfg.get("datasets.scanned_docs.n_documents", 6))
    pages = int(cfg.get("datasets.scanned_docs.pages_per_doc", 24))
    dpi = int(cfg.get("datasets.scanned_docs.dpi", 150))
    with_figs = bool(cfg.get("datasets.scanned_docs.with_figures", True))
    ids = list(cfg.get("datasets.scanned_docs.gutenberg_ids", []) or [])

    cache = cfg.path("paths.datasets_dir") / "scanned_docs" / "gutenberg"
    corpora = _fetch_gutenberg(ids, cache, log)
    paras_all = [p for text in corpora for p in _clean(text)]
    if not paras_all:
        paras_all = _clean(_BUNDLED_TEXT * 80)

    cols = max(40, int(dpi * 0.42))
    max_lines = max(20, int(11.69 * dpi / (dpi * 0.24)) - 8)
    built = 0
    para_cursor = 0
    for d_idx in range(n_docs):
        doc_id = f"scan_report_{d_idx + 1:02d}"
        out_pdf = docs_dir / f"{doc_id}.pdf"
        if out_pdf.exists() and not force:
            log.info("  ✓ %s exists (use --force to rebuild)", doc_id)
            built += 1
            continue
        title = f"SHINRAI Scanned Report {d_idx + 1:02d} (OCR fixture)"
        page_imgs: list[Image.Image] = []
        for p in range(1, pages + 1):
            lines, para_cursor = _wrap(paras_all, para_cursor, cols, max_lines)
            if para_cursor >= len(paras_all):
                para_cursor = 0  # wrap around; keeps every page full
            fig = _figure_png(d_idx * 100 + p) if (with_figs and p % 4 == 0) else None
            page_imgs.append(_render_page(lines, p, pages, title, dpi, fig))
        out_pdf.parent.mkdir(parents=True, exist_ok=True)
        page_imgs[0].save(
            out_pdf, save_all=True, append_images=page_imgs[1:], resolution=float(dpi)
        )
        log.info("  built %s — %d image pages (%.1f MB)", doc_id, pages, out_pdf.stat().st_size / 1e6)
        built += 1
    return built


def _build_custom(cfg: Config, docs_dir: Path, force: bool, log) -> int:
    """Use REAL scanned PDFs from datasets_fb/scanned_docs/source/. Already-image
    PDFs are copied; text-bearing PDFs are rasterized to image-only so OCR fires."""
    src = cfg.path("paths.datasets_dir") / "scanned_docs" / "source"
    src.mkdir(parents=True, exist_ok=True)
    pdfs = sorted(p for p in src.iterdir() if p.suffix.lower() == ".pdf")
    if not pdfs:
        log.warning("custom source empty — drop scanned PDFs into %s", src)
        return 0
    dpi = int(cfg.get("datasets.scanned_docs.dpi", 150))
    built = 0
    for pdf in pdfs:
        out_pdf = docs_dir / f"{pdf.stem}.pdf"
        if out_pdf.exists() and not force:
            built += 1
            continue
        rasterized = _rasterize_pdf(pdf, out_pdf, dpi, log)
        if not rasterized:
            out_pdf.write_bytes(pdf.read_bytes())  # already image-only → pass through
            log.info("  passthrough %s (could not rasterize; assuming scanned)", pdf.name)
        built += 1
    return built


def _rasterize_pdf(src: Path, dst: Path, dpi: int, log) -> bool:
    """Render each page of a PDF to an image and re-save as an image-only PDF.
    Needs pypdfium2 (optional). Returns False if unavailable."""
    try:
        import pypdfium2 as pdfium  # type: ignore
    except Exception:  # noqa: BLE001
        log.debug("  pypdfium2 not installed — cannot rasterize %s", src.name)
        return False
    try:
        pdf = pdfium.PdfDocument(str(src))
        scale = dpi / 72.0
        imgs = [pdf[i].render(scale=scale).to_pil().convert("RGB") for i in range(len(pdf))]
        if not imgs:
            return False
        imgs[0].save(dst, save_all=True, append_images=imgs[1:], resolution=float(dpi))
        log.info("  rasterized %s — %d pages", src.name, len(imgs))
        return True
    except Exception as exc:  # noqa: BLE001
        log.warning("  rasterize %s failed: %s", src.name, exc)
        return False


def main() -> int:
    ap = argparse.ArgumentParser(description="Build the scanned-PDF OCR test corpus.")
    ap.add_argument("--config", default=None)
    ap.add_argument("--force", action="store_true", help="rebuild PDFs that already exist")
    args = ap.parse_args()

    cfg = load_config(args.config)
    log = setup_logging(cfg, "make_scanned_pdfs")

    docs_dir = cfg.path("paths.datasets_dir") / "scanned_docs" / "documents"
    docs_dir.mkdir(parents=True, exist_ok=True)
    source = str(cfg.get("datasets.scanned_docs.source", "synthetic")).lower()

    log.info("building scanned corpus (source=%s) → %s", source, docs_dir)
    if source == "custom":
        n = _build_custom(cfg, docs_dir, args.force, log)
    elif str(cfg.get("datasets.scanned_docs.synthetic_style", "corporate_report")).lower() == "gutenberg":
        n = _build_synthetic(cfg, docs_dir, args.force, log)
    else:
        n = _build_corporate_reports(cfg, docs_dir, args.force, log)
    log.info("scanned corpus ready: %d document(s) in %s", n, docs_dir)
    if n == 0:
        log.error("no documents produced — check the source configuration")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
