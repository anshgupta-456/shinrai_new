"""make_text_reports.py — born-digital multi-page finance/sales reports for eval
WITHOUT OCR. Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Same corporate-report *content* as the scanned corpus (tables, narrative, numbers)
as plain UTF-8 text files. Ingest uses the plain-text lane — Paddle OCR is never
called even when SHINRAI_OCR_URL is set on the sidecar (PDFs with OCR enabled
still rasterize low-density pages inside LiteParse).

Output: datasets/text_reports/documents/text_report_001.txt …

Run:  python evaluation/scripts/make_text_reports.py [--config config.no-ocr.yaml] [--force]
"""
from __future__ import annotations

import argparse
import sys
import textwrap
from pathlib import Path
from typing import Any

from utils import Config, load_config, setup_logging

from make_scanned_pdfs import (  # noqa: E402
    CorpIdentity,
    _corp_financials,
    _corp_identity,
    _corp_rng,
    _fmt_millions,
    _fmt_pct,
    assert_identity_unique,
)

_SECTIONS = [
    "Executive Summary",
    "Financial Highlights",
    "Revenue Analysis",
    "Sales by Region",
    "Product Segment Performance",
    "Operating Expenses",
    "Balance Sheet Summary",
    "Cash Flow Statement",
    "Capital Expenditure",
    "Customer and Pipeline Metrics",
    "Risk Factors",
    "Management Commentary",
    "Notes to Statements",
    "Segment Reporting",
    "Appendix",
]

# Form feed between logical pages (readable in editors; ingest treats file as text).
_PAGE_SEP = "\f\n"


def _table(headers: list[str], rows: list[list[str]]) -> str:
    w = [max(len(headers[i]), *(len(str(r[i])) for r in rows)) for i in range(len(headers))]
    lines = ["  ".join(h.ljust(w[i]) for i, h in enumerate(headers))]
    lines.append("  ".join("-" * w[i] for i in range(len(headers))))
    for row in rows:
        lines.append("  ".join(str(c).ljust(w[i]) for i, c in enumerate(row)))
    return "\n".join(lines)


def _wrap(body: str, width: int = 96) -> str:
    out: list[str] = []
    for para in body.split("\n"):
        para = para.strip()
        if not para:
            out.append("")
            continue
        out.extend(textwrap.wrap(para, width=width))
    return "\n".join(out)


def _page_cover(ident: CorpIdentity) -> str:
    return "\n".join(
        [
            ident.company,
            ident.report_kind,
            f"Fiscal Year {ident.fy} - {ident.quarter}",
            "",
            "CONFIDENTIAL - INTERNAL DISTRIBUTION ONLY",
        ]
    )


def _page_toc(ident: CorpIdentity, sections: list[str]) -> str:
    lines = [ident.line, "", "Table of Contents", ""]
    for i, sec in enumerate(sections, 1):
        lines.append(f"{i}. {sec}")
    return "\n".join(lines)


def _fill_body_page(slot: int, rng: Any, fin: dict[str, float], ident: CorpIdentity) -> str:
    regions = ["Americas", "EMEA", "APAC", "Japan"]
    products = ["Enterprise", "Mid-Market", "Public Sector", "Partner"]
    quarter, fy = ident.quarter, ident.fy
    # Running header (W0.1b): without it only the cover names the company, so every
    # chunk that actually holds a number is lexically anonymous and a company-named
    # query can match only the cover — which contains none of the data being asked for.
    blocks: list[str] = [ident.line]

    if slot == 0:
        blocks.append("Executive Summary")
        blocks.append(
            _wrap(
                f"Consolidated revenue was {_fmt_millions(fin['revenue'])} million USD for {quarter} "
                f"FY{fy}. Gross margin reached {_fmt_pct(fin['margin'])} and net income was "
                f"{_fmt_millions(fin['net'])} million. Headcount: {fin['headcount']:,} employees."
            )
        )
        blocks.append(
            _wrap(
                "Management noted stable enterprise renewals, disciplined operating expense, and "
                "continued investment in document automation and on-premises AI infrastructure."
            )
        )
        blocks.append(
            _wrap(
                "Regional performance remained balanced across Americas, EMEA, APAC, and Japan with "
                "no single geography exceeding forty percent of consolidated revenue during the period."
            )
        )
    elif slot == 1:
        blocks.append("Financial Highlights (USD millions)")
        blocks.append(
            _table(
                ["Line Item", quarter, "Prior Year"],
                [
                    ["Net Revenue", _fmt_millions(fin["revenue"]), _fmt_millions(fin["revenue"] * 0.91)],
                    ["Cost of Revenue", _fmt_millions(fin["cogs"]), _fmt_millions(fin["cogs"] * 0.93)],
                    ["Gross Profit", _fmt_millions(fin["gross"]), _fmt_millions(fin["gross"] * 0.89)],
                    ["Operating Expenses", _fmt_millions(fin["opex"]), _fmt_millions(fin["opex"] * 0.95)],
                    ["EBITDA", _fmt_millions(fin["ebitda"]), _fmt_millions(fin["ebitda"] * 0.88)],
                    ["Net Income", _fmt_millions(fin["net"]), _fmt_millions(fin["net"] * 0.86)],
                ],
            )
        )
    elif slot == 2:
        blocks.append("Quarterly Revenue Trend")
        blocks.append(
            _wrap(
                "Q1-Q4 revenue indices (normalized): "
                + ", ".join(f"Q{i+1}={rng.randint(85, 120)}" for i in range(4))
                + f". Peak quarter revenue estimate: {_fmt_millions(fin['revenue'] * 1.08)} million."
            )
        )
        blocks.append(
            _wrap(
                "Seasonal uplift in Q4 reflected enterprise renewal cycles and public-sector budget "
                "releases. Q1 remained the softest quarter due to calendar-year procurement delays."
            )
        )
    elif slot == 3:
        blocks.append("Sales by Region")
        shares = [rng.uniform(18, 35) for _ in regions]
        total = sum(shares)
        rows = []
        for reg, sh in zip(regions, shares):
            rev = fin["revenue"] * sh / total
            rows.append([reg, _fmt_millions(rev), _fmt_pct(rng.uniform(-2, 14)), _fmt_pct(100 * sh / total)])
        blocks.append(_table(["Region", "Revenue", "YoY %", "Share"], rows))
    elif slot == 4:
        blocks.append("Revenue Mix by Segment")
        mix = [rng.uniform(15, 35) for _ in products]
        mt = sum(mix)
        for prod, m in zip(products, mix):
            blocks.append(f"{prod}: {_fmt_pct(100 * m / mt)} of segment revenue.")
    elif slot == 5:
        blocks.append("Product Line Performance")
        rows = [
            [p, f"{rng.randint(1200, 9800):,}", _fmt_millions(rng.uniform(40, fin["revenue"] * 0.35)), _fmt_pct(rng.uniform(28, 62))]
            for p in products
        ]
        blocks.append(_table(["Product", "Units", "Revenue", "GM%"], rows))
    elif slot == 6:
        blocks.append("Operating Expense Detail")
        blocks.append(
            _table(
                ["Category", "Amount", "% Rev"],
                [
                    ["Sales and Marketing", _fmt_millions(fin["opex"] * 0.38), _fmt_pct(100 * fin["opex"] * 0.38 / fin["revenue"])],
                    ["R and D", _fmt_millions(fin["opex"] * 0.27), _fmt_pct(100 * fin["opex"] * 0.27 / fin["revenue"])],
                    ["G and A", _fmt_millions(fin["opex"] * 0.35), _fmt_pct(100 * fin["opex"] * 0.35 / fin["revenue"])],
                    ["Total OpEx", _fmt_millions(fin["opex"]), _fmt_pct(100 * fin["opex"] / fin["revenue"])],
                ],
            )
        )
    elif slot == 7:
        blocks.append("Balance Sheet Summary")
        assets = fin["revenue"] * rng.uniform(1.8, 2.6)
        blocks.append(
            _table(
                ["Line", "USD mm"],
                [
                    ["Cash", _fmt_millions(assets * 0.18)],
                    ["Receivables", _fmt_millions(assets * 0.22)],
                    ["Inventory", _fmt_millions(assets * 0.14)],
                    ["PP and E net", _fmt_millions(assets * 0.31)],
                    ["Total Assets", _fmt_millions(assets)],
                    ["Long-term Debt", _fmt_millions(assets * 0.28)],
                    ["Total Equity", _fmt_millions(assets * 0.42)],
                ],
            )
        )
    elif slot == 8:
        blocks.append("Cash Flow Statement")
        cfo = fin["net"] * rng.uniform(1.1, 1.4)
        cfi = -fin["capex"]
        cff = -fin["net"] * rng.uniform(0.2, 0.5)
        blocks.append(
            _table(
                ["Activity", "USD mm"],
                [
                    ["Cash from Operations", _fmt_millions(cfo)],
                    ["Capital Expenditures", _fmt_millions(cfi)],
                    ["Financing Cash Flow", _fmt_millions(cff)],
                    ["Net Change in Cash", _fmt_millions(cfo + cfi + cff)],
                ],
            )
        )
        blocks.append(f"Capex for the period: {_fmt_millions(fin['capex'])} million.")
    else:
        blocks.append("Management Commentary and Risk Factors")
        blocks.append(
            _wrap(
                f"FX volatility may affect EMEA and Japan results. Top-10 customers represent "
                f"{_fmt_pct(rng.uniform(22, 38))} of TTM revenue. Sales added "
                f"{rng.randint(12, 85)} quota-carrying reps in {quarter}."
            )
        )
        blocks.append(
            _wrap(
                "Pipeline coverage ratio: "
                + ", ".join(f"Q+{i+1}={rng.uniform(1.2, 3.5):.1f}x" for i in range(4))
                + "."
            )
        )

    return "\n\n".join(blocks)


def build_report_txt(doc_idx: int, pages: int, out_path: Path) -> None:
    rng = _corp_rng(doc_idx)
    ident = _corp_identity(doc_idx)
    fin = _corp_financials(rng)

    parts: list[str] = [_page_cover(ident)]
    if pages > 1:
        parts.append(_page_toc(ident, _SECTIONS[: min(12, pages - 2)]))

    # A slot is rendered ONCE and reused wherever it recurs (W0.1c). Previously
    # each recurrence drew fresh values from the advancing rng, so "Quarterly
    # Revenue Trend" appeared three times in one document with three different
    # number sets — a question about it has no determinate answer.
    body_pages = max(0, pages - 2) if pages > 2 else max(0, pages - 1)
    rendered: dict[int, str] = {}
    for i in range(body_pages):
        slot = i % 10
        if slot not in rendered:
            rendered[slot] = _fill_body_page(slot, rng, fin, ident)
        parts.append(rendered[slot])

    out_path.write_text(_PAGE_SEP.join(parts), encoding="utf-8")


def build_corpus(cfg: Config, docs_dir: Path, force: bool, log) -> int:
    n_docs = int(cfg.get("datasets.text_reports.n_documents", 100))
    pages = int(cfg.get("datasets.text_reports.pages_per_doc", 25))
    assert_identity_unique(n_docs)  # W0.1a — a collision makes answer accuracy unmeasurable
    if force:
        for stale in docs_dir.glob("*.pdf"):
            stale.unlink()
            log.info("  removed stale PDF %s", stale.name)
    built = 0
    for d_idx in range(n_docs):
        doc_id = f"text_report_{d_idx + 1:03d}"
        out_txt = docs_dir / f"{doc_id}.txt"
        stale_pdf = docs_dir / f"{doc_id}.pdf"
        if out_txt.exists() and not force:
            log.info("  ✓ %s exists (use --force to rebuild)", doc_id)
            built += 1
            continue
        out_txt.parent.mkdir(parents=True, exist_ok=True)
        if stale_pdf.exists():
            stale_pdf.unlink()
            log.info("  removed stale PDF %s (txt lane avoids OCR)", doc_id)
        build_report_txt(d_idx, pages, out_txt)
        log.info("  built %s — %d-page text file (%.2f MB)", doc_id, pages, out_txt.stat().st_size / 1e6)
        built += 1
    return built


def main() -> int:
    ap = argparse.ArgumentParser(description="Build born-digital finance report .txt files (no OCR).")
    ap.add_argument("--config", default=None)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    cfg = load_config(args.config)
    log = setup_logging(cfg, "make_text_reports")
    docs_dir = cfg.path("paths.datasets_dir") / "text_reports" / "documents"
    docs_dir.mkdir(parents=True, exist_ok=True)
    log.info("building text-report corpus → %s", docs_dir)
    n = build_corpus(cfg, docs_dir, args.force, log)
    log.info("text-report corpus ready: %d document(s)", n)
    return 0 if n else 1


if __name__ == "__main__":
    sys.exit(main())
