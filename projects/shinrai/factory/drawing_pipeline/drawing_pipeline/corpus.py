"""Customer corpus for the Sketch tab — the raw AIテストデータ drawings, read in place.

`FACTORY_CORPUS_DIR` points at the unpacked folder (簡単 / 普通 / 複雑 tier dirs, plus
the guide PDF at its root). No manifest is needed: the tree IS the manifest. Slugs
`c001…` follow (tier, relative path) order, so they stay put while the folder does.
Unset or missing dir → an empty list, and the Sketch picker simply hides.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import functools
import os
import re
from pathlib import Path

SLUG_RE = re.compile(r"^c[0-9]{3}$")
TIERS = {
    "簡単": "easy",
    "普通": "standard",
    "複雑": "complex",
    "easy": "easy",
    "standard": "standard",
    "complex": "complex",
}
ORDER = {"easy": 0, "standard": 1, "complex": 2, "guide": 3, "unknown": 4}


def root():
    return Path(os.environ.get("FACTORY_CORPUS_DIR") or "")


def drawings():
    base = root()
    usable = bool(str(os.environ.get("FACTORY_CORPUS_DIR") or "")) and base.is_dir()
    return {True: lambda: _scan(str(base)), False: lambda: ()}[usable]()


def find(slug):
    matches = tuple(row for row in drawings() if row["slug"] == slug and SLUG_RE.match(slug))
    return (matches + (None,))[0]


def payload():
    rows = tuple({key: row[key] for key in ("slug", "drawing_id", "tier", "filename", "pages")} for row in drawings())
    return {"corpus": "ai-test-data", "count": len(rows), "drawings": list(rows)}


@functools.lru_cache(maxsize=4)
def _scan(base):
    top = Path(base)
    pdfs = tuple(p for p in top.rglob("*") if p.is_file() and p.suffix.lower() == ".pdf" and not p.name.startswith("."))
    keyed = sorted(((_tier(top, p), p.relative_to(top).as_posix(), p) for p in pdfs), key=lambda t: (ORDER[t[0]], t[1]))
    return tuple(
        {
            "slug": f"c{index:03d}",
            "drawing_id": rel,
            "tier": tier,
            "filename": path.name,
            "pages": _pages(path),
            "path": path,
        }
        for index, (tier, rel, path) in enumerate(keyed, start=1)
    )


def _tier(top, path):
    dirs = path.relative_to(top).parts[:-1]
    named = tuple(TIERS[d] for d in dirs if d in TIERS)
    return (named + ({True: "guide", False: "unknown"}[len(dirs) == 0],))[0]


def _pages(path):
    try:
        import pypdfium2 as pdfium

        doc = pdfium.PdfDocument(str(path))
        try:
            return len(doc)
        finally:
            doc.close()
    except Exception:
        return 1
