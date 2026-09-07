"""What one page says its part measures — a focused read, not a whole SketchIR.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

WHY A SEPARATE READ. Deciding whether a document's pages describe one part or several
needs one number per page: the overall size. `extract_sketch_ir_qwen9b` returns a whole
IR and, measured 2026-09-07, comes back with NO entities on easy_drawing_1's first page —
the very page the decision turns on — while a focused extent question reads that same
page as 80 x 80 x 8 exactly, and its sibling as 72 x 54 x 8. Across the seven customer
pages the focused read was exact on all seven.

The difference is the size of the question. Asked for a graph of entities, dimensions,
features and ops the model has many ways to produce something the schema rejects; asked
for two numbers it answers two numbers.

FAIL-SOFT BY DESIGN. Every failure here is a ``None``, which `page_catalog` reads as
"this page abstains" — never as evidence of a second part. A lane that is down leaves
every page ``None`` and the document stays whole, which is the behaviour that predates
this module.
"""
from __future__ import annotations

import base64
import io
import json
import os
from pathlib import Path

_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["overall_width_mm", "overall_height_mm", "thickness_mm"],
    "properties": {
        "overall_width_mm": {"type": "number"},
        "overall_height_mm": {"type": "number"},
        "thickness_mm": {"type": "number"},
    },
}
_PROMPT = (
    "A Japanese mechanical drawing of a sheet-metal part.\n"
    "Read the OVERALL outside width and height of the part from its dimension lines, and "
    "its material thickness (written t3.2, 1.6t, SPHC 3.2t, or in the material row).\n"
    "All in millimetres. If several parts are drawn, report the largest.\n"
    "Report only what is written on the sheet. Do not compute and do not invent."
)
#: A page's part is at least this big; below it the reading is noise, not an outline.
MIN_MM = 1.0
#: And no bigger than this — a sheet of steel is not fifty metres across.
MAX_MM = 50_000.0
#: One page is a small question. This is generous for a warm GPU and short for a hang.
TIMEOUT_S = float(os.environ.get("FACTORY_PAGE_EXTENT_TIMEOUT", "180"))


def _b64(png: Path, max_side: int = 1600) -> str | None:
    try:
        from PIL import Image

        with Image.open(png) as im:
            im = im.convert("L")
            if max(im.size) > max_side:
                im.thumbnail((max_side, max_side), Image.LANCZOS)
            buf = io.BytesIO()
            im.save(buf, format="PNG")
        return base64.b64encode(buf.getvalue()).decode()
    except Exception:  # noqa: BLE001
        return None


async def read_page_extent(png: Path) -> tuple[float, ...] | None:
    """``(width, height[, thickness])`` in mm as this page reads, or ``None``."""
    try:
        import httpx

        from extract_sketch_qwen9b import DEFAULT_QWEN9B_MODEL, DEFAULT_QWEN9B_URL

        base = (DEFAULT_QWEN9B_URL or "").rstrip("/")
        if not base:
            return None
        img = _b64(png)
        if img is None:
            return None
        body = {
            "model": DEFAULT_QWEN9B_MODEL,
            "temperature": 0.0,
            "max_tokens": 400,
            "messages": [{"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img}"}},
                {"type": "text", "text": _PROMPT},
            ]}],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "extent", "strict": True, "schema": _SCHEMA},
            },
        }
        headers = {}
        try:
            from factory_vlm_spark import openai_auth_headers

            headers = openai_auth_headers() or {}
        except Exception:  # noqa: BLE001
            headers = {}
        async with httpx.AsyncClient(timeout=TIMEOUT_S) as client:
            resp = await client.post(
                f"{base}/chat/completions", json=body, headers=headers
            )
        if resp.status_code >= 400:
            return None
        content = resp.json()["choices"][0]["message"].get("content") or ""
        data = json.loads(content)
        w = float(data["overall_width_mm"])
        h = float(data["overall_height_mm"])
        t = float(data.get("thickness_mm") or 0)
        if not (MIN_MM <= w <= MAX_MM and MIN_MM <= h <= MAX_MM):
            return None
        # THICKNESS IS PART OF THE SIZE. Measured 2026-09-07, normaldrawing_2's two pages
        # each carry a 110 x 110 plate — part 1 at t1.6 and part 3 at t3.2. On outline
        # alone they are the same part; they are not. Two views of ONE part state the
        # same gauge, so including it separates the first case without touching the
        # second. A gauge nobody read is dropped rather than compared against.
        return (w, h, t) if MIN_MM * 0.1 <= t <= MAX_MM else (w, h)
    except Exception:  # noqa: BLE001 — a page we cannot measure abstains
        return None


async def read_page_extents(pages: list[Path]) -> list[tuple[float, ...] | None]:
    """One focused read per page, in order. Never raises."""
    out: list[tuple[float, ...] | None] = []
    for page in pages:
        out.append(await read_page_extent(page))
    return out
