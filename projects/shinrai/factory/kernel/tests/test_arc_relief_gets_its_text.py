"""The arc lane was reading the wrong key and therefore reading nothing.

MEASURED 2026-09-10, normaldrawing_1. The saddle shipped 1150 x 550 x 3.2 -- an EXACT
envelope -- with a 64 % volume error, because the R551/R576 arc was never cut out of it.

`apply_arc_relief` is handed `ocr_text` as `ir.metadata.ocr_text` OR a fallback join over
the payload chunks. On that job `ir.metadata.ocr_text` is empty, so the fallback runs, and
the fallback read only `chunk["content"]`. Every chunk the direct-OCR rescue inserts is
keyed `text`. The ingest sidecar is degraded on the Phase-0 box, so EVERY job goes through
that rescue -- so the argument was "" on every job, `radius_callouts` never saw a radius,
and `find_arc_relief` truthfully answered "no dimension stack overshoots the part".

One key. It silently disabled the lane on exactly the jobs that needed it.
"""
from __future__ import annotations

import io
import re
from pathlib import Path

from factory_kernel.arc_relief import radius_callouts

_PIPELINE = (
    Path(__file__).resolve().parents[2] / "vision" / "factory_pipeline.py"
)


def _chunk_text(payload: dict) -> str:
    """The canonical accessor's rule, mirrored: `content` OR `text`."""
    return "\n".join(
        str(c.get("content") or c.get("text") or "") for c in (payload.get("chunks") or [])
    )


def test_the_rescue_shape_is_unreadable_by_the_old_rule() -> None:
    """A direct-OCR payload keyed `text` yields nothing under a content-only join."""
    payload = {"chunks": [{"text": "R551\nR576\n3.2t", "page_start": 1, "source": "direct_ocr"}]}
    content_only = "\n".join(str(c.get("content") or "") for c in payload["chunks"])
    assert content_only == ""                      # the bug
    assert "R551" in _chunk_text(payload)           # the fix


def test_radii_are_found_once_the_text_arrives() -> None:
    """The lane's own reader does find the printed radii — it was never given them."""
    payload = {"chunks": [{"text": "R551\nR576\n3.2t"}]}
    radii = radius_callouts(_chunk_text(payload))
    assert 551.0 in radii and 576.0 in radii
    # And nothing at all when the text is withheld, which is what was happening.
    assert radius_callouts("") == []


def test_the_call_site_uses_the_canonical_accessor() -> None:
    """Pin the fix at the seam, so a future edit cannot quietly reintroduce the join."""
    src = io.open(_PIPELINE, encoding="utf-8").read()
    call = re.search(r"apply_arc_relief\((.*?)\n        \)", src, re.S)
    assert call is not None, "apply_arc_relief call site not found"
    body = call.group(1)
    assert "ocr_text_from_ingest(payload)" in body
    assert 'c.get("content")' not in body, "the content-only join is back"
