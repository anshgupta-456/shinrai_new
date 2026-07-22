#!/usr/bin/env python3
"""Build manifest.json for Shinrai-Factory AIテストデータ customer PDF corpus.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Usage:
  python3 build_ai_test_manifest.py /path/to/AIテストデータ -o /mnt/e/ai/datasets/factory/ai-test-data
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

TIER_MAP = {
    "簡単": "easy",
    "普通": "standard",
    "複雑": "complex",
}


def _page_count(pdf: Path) -> int:
    try:
        import fitz  # type: ignore[import-untyped]

        doc = fitz.open(pdf)
        n = doc.page_count
        doc.close()
        return n
    except Exception:
        pass
    try:
        import pypdfium2 as pdfium  # type: ignore[import-untyped]

        doc = pdfium.PdfDocument(pdf.read_bytes())
        try:
            return len(doc)
        finally:
            doc.close()
    except Exception:
        return 0


def _copy_corpus(src: Path, dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    for tier_ja, tier_en in TIER_MAP.items():
        tier_src = src / tier_ja
        if not tier_src.is_dir():
            continue
        tier_dest = dest / tier_en
        tier_dest.mkdir(parents=True, exist_ok=True)
        for pdf in sorted(tier_src.glob("*.pdf")):
            shutil.copy2(pdf, tier_dest / pdf.name)
    guide = src / "図面をもとにした入力例.pdf"
    if guide.is_file():
        (dest / "guide").mkdir(parents=True, exist_ok=True)
        shutil.copy2(guide, dest / "guide" / guide.name)


def build_manifest(src: Path, *, dest: Path | None = None) -> dict:
    samples: list[dict] = []
    root = dest or src

    for tier_ja, tier_en in TIER_MAP.items():
        tier_dir = (dest / tier_en) if dest else (src / tier_ja)
        if not tier_dir.is_dir():
            continue
        for pdf in sorted(tier_dir.glob("*.pdf")):
            rel = pdf.relative_to(root)
            samples.append(
                {
                    "id": pdf.stem[:120],
                    "tier": tier_en,
                    "path": str(rel).replace("\\", "/"),
                    "filename": pdf.name,
                    "pages": _page_count(pdf),
                    "bytes": pdf.stat().st_size,
                }
            )

    guide_dir = (dest / "guide") if dest else src
    guide_pdf = guide_dir / "図面をもとにした入力例.pdf"
    if not guide_pdf.is_file() and (src / "図面をもとにした入力例.pdf").is_file():
        guide_pdf = src / "図面をもとにした入力例.pdf"
    if guide_pdf.is_file():
        rel = guide_pdf.relative_to(root) if guide_pdf.is_relative_to(root) else guide_pdf.name
        samples.append(
            {
                "id": "input-example-guide",
                "tier": "guide",
                "path": str(rel).replace("\\", "/"),
                "filename": guide_pdf.name,
                "pages": _page_count(guide_pdf),
                "bytes": guide_pdf.stat().st_size,
            }
        )

    by_tier: dict[str, int] = {}
    for s in samples:
        by_tier[s["tier"]] = by_tier.get(s["tier"], 0) + 1

    return {
        "corpus": "ai-test-data",
        "description": "Shinrai-Factory customer AI test PDFs (簡単/普通/複雑 + input guide)",
        "producer": "SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社",
        "built_at": datetime.now(timezone.utc).isoformat(),
        "sample_count": len(samples),
        "by_tier": by_tier,
        "samples": samples,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Build AIテストデータ manifest for FACTORY eval")
    ap.add_argument("source", type=Path, help="Path to AIテストデータ folder")
    ap.add_argument("-o", "--output", type=Path, help="Stage corpus copy + write manifest here")
    ap.add_argument("--copy", action="store_true", help="Copy PDFs into output tree")
    args = ap.parse_args()

    src: Path = args.source.expanduser().resolve()
    if not src.is_dir():
        print(f"source missing: {src}", file=sys.stderr)
        return 1

    dest = args.output.expanduser().resolve() if args.output else None
    if dest and args.copy:
        _copy_corpus(src, dest)

    manifest = build_manifest(src, dest=dest)
    out_dir = dest or src
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = out_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {manifest_path} ({manifest['sample_count']} samples)")
    for tier, n in sorted(manifest["by_tier"].items()):
        print(f"  {tier}: {n}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
