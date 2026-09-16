"""Walk the 69-drawing corpus through Stage 1 and print the manifest.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import defaultdict
from dataclasses import dataclass
from itertools import chain
from pathlib import Path

from linear8.render import raster
from linear8.types import RasterResult

_TIER_DIR = {
    "簡単": ("easy", "簡単"),
    "普通": ("standard", "普通"),
    "複雑": ("complex", "複雑"),
}


@dataclass(frozen=True)
class DrawingRow:
    tier: str
    tier_ja: str
    path: Path
    sha256: str
    pages: int
    widths: tuple[int, ...]
    heights: tuple[int, ...]
    segment_counts: tuple[int, ...]
    rendered: int
    seconds: float


@dataclass(frozen=True)
class CorpusReport:
    root: Path
    rows: tuple[DrawingRow, ...]
    files: int
    distinct_sha: int
    pages: int
    vector_pages: int
    empty_page_sets: int
    duplicate_groups: tuple[tuple[str, ...], ...]
    seconds: float


def iter_corpus(root: Path) -> tuple[tuple[str, str, Path], ...]:
    pdfs = tuple(sorted(root.rglob("*.pdf")))
    return tuple(chain.from_iterable(_tier_row(root, path) for path in pdfs))


def raster_corpus(root: Path, out_root: Path) -> CorpusReport:
    started = time.perf_counter()
    items = iter_corpus(root)
    rows = tuple(
        _row_from_result(tier, tier_ja, path, raster(path, out_root / tier / path.stem))
        for tier, tier_ja, path in items
    )
    by_hash: dict[str, list[Path]] = defaultdict(list)
    for row in rows:
        by_hash[row.sha256].append(row.path)
    duplicate_groups = tuple(
        tuple(str(path) for path in paths)
        for paths in by_hash.values()
        for _ in paths[1:2]
    )
    report = CorpusReport(
        root=root,
        rows=rows,
        files=len(rows),
        distinct_sha=len({row.sha256 for row in rows} - {""}),
        pages=sum(row.pages for row in rows),
        vector_pages=sum(min(1, n) for row in rows for n in row.segment_counts),
        empty_page_sets=sum(1 - min(1, row.pages) for row in rows),
        duplicate_groups=duplicate_groups,
        seconds=time.perf_counter() - started,
    )
    out_root.mkdir(parents=True, exist_ok=True)
    (out_root / "stage1_manifest.json").write_text(
        json.dumps(_report_json(report), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (out_root / "stage1_report.txt").write_text(format_report(report), encoding="utf-8")
    return report


def format_report(report: CorpusReport) -> str:
    lines = [
        "STAGE 1 RASTER  dpi=200",
        f"root: {report.root}",
        (
            f"files={report.files}  distinct_sha={report.distinct_sha}  "
            f"pages={report.pages}  vector_pages={report.vector_pages}  "
            f"empty={report.empty_page_sets}  seconds={report.seconds:.1f}"
        ),
        "",
        f"{'TIER':<10} {'PAGES':>5}  {'SIZE_PX':<28} {'SEGS':>6} {'SEC':>6}  SHA8      FILE",
    ]
    lines.extend(_format_row(row) for row in report.rows)
    lines.append("")
    lines.append("DUPLICATES (same bytes, different paths):")
    lines.append(_join_or_none(tuple("  " + " == ".join(group) for group in report.duplicate_groups)))
    lines.append("EMPTY PAGE SETS (unrenderable or missing):")
    empty_paths = tuple(str(row.path) for row in report.rows for _ in range(1 - min(1, row.pages)))
    lines.append(_join_or_none(tuple("  " + path for path in empty_paths)))
    return "\n".join(lines) + "\n"


def _join_or_none(lines: tuple[str, ...]) -> str:
    return "\n".join(lines) or "  (none)"


def _format_row(row: DrawingRow) -> str:
    sizes = ";".join(f"{w}x{h}" for w, h in zip(row.widths, row.heights)) or "-"
    segs = ";".join(str(n) for n in row.segment_counts) or "-"
    return (
        f"{row.tier:<10} {row.pages:>5}  {sizes:<28} {segs:>6} {row.seconds:>6.2f}  "
        f"{row.sha256[:8]:<8}  {row.path.name}"
    )


def _tier_row(root: Path, path: Path) -> tuple[tuple[str, str, Path], ...]:
    rel = path.relative_to(root)
    keys = rel.parts + tuple(part.split("-")[0] for part in rel.parts)
    mapped = tuple(filter(None, (_TIER_DIR.get(key) for key in keys)))
    return tuple((mapped[0][0], mapped[0][1], path) for _ in mapped[:1])


def _row_from_result(tier: str, tier_ja: str, path: Path, result: RasterResult) -> DrawingRow:
    _safe_print(result.as_text())
    return DrawingRow(
        tier=tier,
        tier_ja=tier_ja,
        path=path,
        sha256=result.sha256,
        pages=len(result.pages),
        widths=tuple(page.width_px for page in result.pages),
        heights=tuple(page.height_px for page in result.pages),
        segment_counts=tuple(len(page.vector_segments) for page in result.pages),
        rendered=sum(page.rendered for page in result.pages),
        seconds=result.seconds,
    )


def _report_json(report: CorpusReport) -> dict:
    return {
        "root": str(report.root),
        "files": report.files,
        "distinct_sha": report.distinct_sha,
        "pages": report.pages,
        "vector_pages": report.vector_pages,
        "empty_page_sets": report.empty_page_sets,
        "seconds": report.seconds,
        "duplicate_groups": [list(group) for group in report.duplicate_groups],
        "drawings": [
            {
                "tier": row.tier,
                "tier_ja": row.tier_ja,
                "path": str(row.path),
                "sha256": row.sha256,
                "pages": row.pages,
                "widths": list(row.widths),
                "heights": list(row.heights),
                "segment_counts": list(row.segment_counts),
                "rendered": row.rendered,
                "seconds": row.seconds,
            }
            for row in report.rows
        ],
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Linear-8 Stage 1 raster over the drawing corpus")
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    report = raster_corpus(args.root, args.out)
    _safe_print(format_report(report))


def _safe_print(text: str) -> None:
    sys.stdout.buffer.write((text + "\n").encode("utf-8", errors="replace"))
    sys.stdout.buffer.flush()


if __name__ == "__main__":
    main()
