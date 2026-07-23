"""FACTORY customer corpus — the 69 real AIテストデータ drawings for the Sketch tab.

Unlike `samples.py` (verified fixtures with golden IR loaded directly), these are
RAW customer PDFs with no ground truth. Selecting one runs the FULL extraction
pipeline (the same path as an operator upload) so the HITL review flow is exercised
on real drawings — never a preloaded golden.

Corpus root is `FACTORY_CORPUS_DIR` (a staged tree with `manifest.json` + tier
dirs). Absent/unbuilt → empty list, so the endpoint is fail-soft on hosts that
have not staged the corpus.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

CORPUS_SLUG_RE = re.compile(r"^c[0-9]{3}$")


@dataclass(frozen=True)
class CorpusDrawing:
    slug: str          # stable url-safe id, e.g. "c001"
    drawing_id: str    # the real (ugly) manifest id
    tier: str
    filename: str
    pdf_path: Path
    pages: int


def _corpus_root() -> Path | None:
    raw = os.environ.get("FACTORY_CORPUS_DIR", "").strip()
    if not raw:
        return None
    root = Path(raw)
    return root if (root / "manifest.json").is_file() else None


def _load_corpus() -> list[CorpusDrawing]:
    root = _corpus_root()
    if root is None:
        return []
    try:
        manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return []
    out: list[CorpusDrawing] = []
    for i, entry in enumerate(manifest.get("samples") or [], start=1):
        rel = str(entry.get("path") or "")
        if not rel:
            continue
        pdf_path = (root / rel).resolve()
        # containment guard: never escape the corpus root via a crafted path
        try:
            pdf_path.relative_to(root.resolve())
        except ValueError:
            continue
        if not pdf_path.is_file():
            continue
        out.append(
            CorpusDrawing(
                slug=f"c{i:03d}",
                drawing_id=str(entry.get("id") or rel),
                tier=str(entry.get("tier") or "unknown"),
                filename=str(entry.get("filename") or pdf_path.name),
                pdf_path=pdf_path,
                pages=int(entry.get("pages") or 1),
            )
        )
    return out


_CORPUS: list[CorpusDrawing] | None = None


def corpus_drawings() -> list[CorpusDrawing]:
    global _CORPUS
    if _CORPUS is None:
        _CORPUS = _load_corpus()
    return _CORPUS


def get_corpus_drawing(slug: str) -> CorpusDrawing:
    if not CORPUS_SLUG_RE.match(slug):
        raise KeyError(slug)
    for d in corpus_drawings():
        if d.slug == slug:
            return d
    raise KeyError(slug)


_TIER_ORDER = {"easy": 0, "standard": 1, "complex": 2, "guide": 3, "unknown": 4}


def list_corpus_payload() -> dict[str, Any]:
    items = sorted(corpus_drawings(), key=lambda d: (_TIER_ORDER.get(d.tier, 9), d.slug))
    return {
        "corpus": "ai-test-data",
        "count": len(items),
        "drawings": [
            {
                "slug": d.slug,
                "drawing_id": d.drawing_id,
                "tier": d.tier,
                "filename": d.filename,
                "pages": d.pages,
            }
            for d in items
        ],
    }
