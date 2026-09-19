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
from collections import Counter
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
    page_ids: tuple[str, ...]
    page_numbers: tuple[int, ...]
    image_paths: tuple[str, ...]
    native_dpi_x: tuple[float, ...]
    native_dpi_y: tuple[float, ...]
    pixel_aspect_source: tuple[float, ...]
    content_rotate: tuple[int, ...]
    content_margin: tuple[float, ...]
    page_rotate: tuple[int, ...]
    upright_applied: tuple[bool, ...]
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


def raster_corpus(root: Path, out_root: Path, *, orient=None) -> CorpusReport:
    started = time.perf_counter()
    items = iter_corpus(root)
    rows = tuple(
        _row_from_result(tier, tier_ja, path, raster(path, out_root / tier / path.stem, orient=orient))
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
        f"{'TIER':<10} {'PAGES':>5}  {'SIZE_PX':<28} {'NATIVE_DPI':<22} {'ROT':<10} {'SEGS':>6} {'SEC':>6}  SHA8      FILE",
    ]
    lines.extend(_format_row(row) for row in report.rows)
    lines.extend(_scan_profile(report))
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
    native = ";".join(
        f"{x:.0f}x{y:.0f}" for x, y in zip(row.native_dpi_x, row.native_dpi_y)
    ) or "-"
    rots = ";".join(str(n) for n in row.page_rotate) or "-"
    return (
        f"{row.tier:<10} {row.pages:>5}  {sizes:<28} {native:<22} {rots:<10} "
        f"{segs:>6} {row.seconds:>6.2f}  {row.sha256[:8]:<8}  {row.path.name}"
    )


def _scan_profile(report: CorpusReport) -> tuple[str, ...]:
    """What the SOURCE held, over the whole corpus.

    This is the block that tells you what the dataset actually is. Spec D2/D3:
    the answer here is "faxes", and naming the standard is more use than a mean.
    """
    pairs = tuple(
        (round(x), round(y))
        for row in report.rows
        for x, y in zip(row.native_dpi_x, row.native_dpi_y)
        if x > 0 and y > 0
    )
    aspects = tuple(x / y for x, y in pairs)
    rots = tuple(n for row in report.rows for n in row.page_rotate)
    counts = Counter(pairs)
    square = sum(1 for a in aspects if 0.98 <= a <= 1.02)
    upright = sum(1 for n in rots if n == 0)
    total = max(len(pairs), 1)
    return (
        "",
        "SCAN PROFILE (what the SOURCE held, from the image object matrix)",
        f"  pages with an embedded image : {len(pairs)}",
        f"  square pixels (within 2%)    : {square}  ({100 * square / total:.0f}%)",
        f"  NON-square                   : {len(pairs) - square}"
        f"  ({100 * (len(pairs) - square) / total:.0f}%)  <- a circle was an ELLIPSE in the source",
        f"  upright pages (/Rotate == 0) : {upright} of {len(rots)}"
        f"  ({100 * upright / max(len(rots), 1):.0f}%)",
        "  native dpi classes:",
        *(
            f"    {x:>4} x {y:<4} dpi   {n:>4} pages  {100 * n / total:>3.0f}%   {_dpi_label(x, y)}"
            for (x, y), n in counts.most_common(6)
        ),
    )


def _dpi_label(x: int, y: int) -> str:
    """Name the standard when the numbers name one. ITU-T T.4 is 203.2 x 97.8.

    SQUARE IS TESTED FIRST. 200x200 sits inside the fax-fine band (195-215 by
    190-205) and is not a fax -- it is a scanner. 204x196 is aspect 1.04 and is
    not square, so ordering square first separates them cleanly.
    """
    return {
        True: "square-pixel scanner",
        False: {
            True: "ITU-T G3 fax, STANDARD vertical",
            False: {
                True: "ITU-T G3 fax, FINE vertical",
                False: "",
            }[195 <= x <= 215 and 190 <= y <= 205],
        }[195 <= x <= 215 and 90 <= y <= 105],
    }[abs(x - y) <= max(2, 0.02 * max(x, y))]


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
        page_ids=tuple(page.page_id for page in result.pages),
        page_numbers=tuple(page.page_number for page in result.pages),
        image_paths=tuple(str(page.image_path) for page in result.pages),
        native_dpi_x=tuple(page.native_dpi_x for page in result.pages),
        native_dpi_y=tuple(page.native_dpi_y for page in result.pages),
        pixel_aspect_source=tuple(page.pixel_aspect_source for page in result.pages),
        content_rotate=tuple(page.content_rotate for page in result.pages),
        content_margin=tuple(page.content_margin for page in result.pages),
        page_rotate=tuple(page.page_rotate for page in result.pages),
        upright_applied=tuple(page.upright_applied for page in result.pages),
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
                "page_ids": list(row.page_ids),
                "page_numbers": list(row.page_numbers),
                "image_paths": list(row.image_paths),
                "native_dpi_x": list(row.native_dpi_x),
                "native_dpi_y": list(row.native_dpi_y),
                "pixel_aspect_source": list(row.pixel_aspect_source),
                "content_rotate": list(row.content_rotate),
                "content_margin": list(row.content_margin),
                "page_rotate": list(row.page_rotate),
                "upright_applied": list(row.upright_applied),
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
    parser.add_argument(
        "--orient-url",
        default="",
        help=(
            "OCR base url used ONLY to decide content orientation (4 reads per "
            "page, argmax on confidence-weighted yield). Omitted means Stage 1 "
            "holds no engine and the rendered frame is kept."
        ),
    )
    args = parser.parse_args(argv)
    report = raster_corpus(args.root, args.out, orient=_orient_reader(args.orient_url))
    _safe_print(format_report(report))


def _orient_reader(url: str):
    """A content-orientation reader, or absence when no url was given."""
    return _ORIENT_ARG[bool(url)](url)


def _no_reader(url: str):
    return None


def _paddle(url: str):
    from linear8.orientation import paddle_reader

    return paddle_reader(url)


_ORIENT_ARG = {True: _paddle, False: _no_reader}


def _safe_print(text: str) -> None:
    sys.stdout.buffer.write((text + "\n").encode("utf-8", errors="replace"))
    sys.stdout.buffer.flush()


if __name__ == "__main__":
    main()
