"""Is this page a drawing? One look, one word back.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

WHY A LOOK AND NOT A SCORE. `page_report.score_page_for_drawing` scores the OCR TEXT, and
on a clean sheet that is right and free. On a bad fax the text is not the page:
590-260625-9253-MH returns 217 characters of garbage (`HOT材5七`, `26一ü6一25 09:5T`, not
one φ), scores 0.0, is filed `document`, and NO GEOMETRY IS EVER BUILT — which is why it
swings 0.0–1.0 across identical runs and has never produced a hole. The pipeline is not
reading that drawing badly; it never reads it at all.

THE SIZE OF THE QUESTION is the whole design, and `page_extents` states the rule this
follows: "asked for a graph of entities, dimensions, features and ops the model has many
ways to produce something the schema rejects; asked for two numbers it answers two
numbers." This asks for one word and a count.

FAIL-SOFT BY DESIGN. Every failure is a ``None``, which `read_pages` treats as "no
opinion" and leaves the text's verdict untouched. A lane that is down leaves the whole
document exactly as it read before this module existed.

AND UPGRADE ONLY, enforced by the caller: a verdict here can rescue a page the text
dismissed and can never take a drawing away. Calling a drawing a document discards the
part; calling a cover sheet a drawing costs one wasted extraction.
"""
from __future__ import annotations

import base64
import io
import json
import os
from pathlib import Path

#: One word and one count. `parts_drawn` is not used to split anything — the splitter is
#: `detect_parts_on_page`, which measures ink — but it is what makes the model commit to
#: having actually looked for geometry rather than pattern-matching on a title block.
_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["kind", "parts_drawn", "has_dimensions", "shape"],
    "properties": {
        "kind": {"type": "string",
                 "enum": ["drawing", "form", "photo", "software_screen", "other"]},
        "parts_drawn": {"type": "integer"},
        "has_dimensions": {"type": "boolean"},
        # WHAT THE PART IS, asked of the thing that can see it. `classify_part_family`
        # decides plate / disk / shaft / bend from OCR STRINGS and never looks at the
        # drawing -- a judgement about shape, made without seeing the shape, on text that
        # arrives as `ł3.2` when the JA engine transliterates a gauge callout. Getting it
        # wrong does not blur a number: it builds the wrong KIND of solid, because a
        # shaft is a revolve and a plate is an extrude.
        #
        # Asked in the vocabulary of WHAT IS DRAWN, not in our taxonomy -- the model
        # should answer about the picture, and the translation is ours to own.
        "shape": {
            "type": "string",
            "enum": ["flat_plate", "disk", "shaft", "bent_sheet", "l_bracket",
                     "box_or_tray", "other"],
        },
    },
}

_PROMPT = (
    "Look at this page and say what it IS. Do not read it in detail.\n\n"
    "kind:\n"
    "  drawing - a part is DRAWN on it, by hand or by CAD, with sizes written against "
    "it. A Japanese fax cover sheet WITH a sketch on it is a drawing.\n"
    "  form    - an order, quote or mail sheet with NO part drawn on it.\n"
    "  photo   - a photograph of a physical object.\n"
    "  software_screen - a SCREENSHOT of a computer program: a window or dialog with a "
    "title bar, buttons (OK / Cancel), tabs, check boxes or text boxes of parameters. "
    "It may show a plate's numbers or even a small preview, but it is the program's "
    "window, not a drawing of a part.\n"
    "  other   - an email printout, a letter, a blank or unreadable page.\n\n"
    "parts_drawn: how many separate parts are drawn (0 if none).\n"
    "has_dimensions: are there dimension lines or numbers measuring the part?\n"
    "shape: what the part IS, from its drawn outline and views --\n"
    "  flat_plate  - a flat sheet or panel, cut and drilled, NOT folded.\n"
    "  disk        - round about one axis: a flange, a washer, a round plate.\n"
    "  shaft       - a turned round bar, often stepped, drawn on its side.\n"
    "  bent_sheet  - a flat sheet FOLDED one or more times (曲げ, Z, U).\n"
    "  l_bracket   - folded once, into an L.\n"
    "  box_or_tray - folded up on several sides, into a tray or hopper.\n"
    "  other       - anything else, or you cannot tell.\n"
    "Judge the SHAPE THAT IS DRAWN, not the words written near it.\n\n"
    "Judge the PAGE, not its print quality. A rough, faint or handwritten sketch with "
    "dimensions is still a drawing."
)

#: One page, one small question. Generous for a warm GPU, short for a hang.
TIMEOUT_S = float(os.environ.get("FACTORY_PAGE_TRIAGE_TIMEOUT", "120"))


def triage_enabled() -> bool:
    """On by default; `FACTORY_PAGE_TRIAGE=0` restores the text-only classification."""
    return os.environ.get("FACTORY_PAGE_TRIAGE", "1").strip().lower() not in (
        "0", "off", "false",
    )


def _b64(png: Path, max_side: int = 1400) -> str | None:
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


def is_a_drawing(verdict: dict | None) -> bool | None:
    """``True`` / ``False`` / ``None`` (no opinion) from one triage answer.

    A page is a drawing when the model says so, and ALSO when it calls the page a form
    but admits a part is drawn on it with dimensions — which is the ordinary shape of a
    Japanese RFQ, a cover sheet with the part sketched underneath. That case is exactly
    the one `form_without_drawing_geometry` records losing three gate fixtures to.
    """
    if not verdict:
        return None
    kind = str(verdict.get("kind") or "")
    if kind == "drawing":
        return True
    if kind in ("form", "other"):
        drawn = int(verdict.get("parts_drawn") or 0)
        if drawn >= 1 and bool(verdict.get("has_dimensions")):
            return True
        return False
    if kind in ("photo", "software_screen"):
        return False
    return None


async def triage_page(png: Path) -> dict | None:
    """What this page is, or ``None`` when nothing could be asked or read."""
    if not triage_enabled():
        return None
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
            "max_tokens": 200,
            "messages": [{"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img}"}},
                {"type": "text", "text": _PROMPT},
            ]}],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "triage", "strict": True, "schema": _SCHEMA},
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
        if str(data.get("kind") or "") not in (
            "drawing", "form", "photo", "software_screen", "other",
        ):
            return None
        return data
    except Exception:  # noqa: BLE001 — a page nobody could look at abstains
        return None


async def triage_pages_verdicts(pages: list[Path]) -> dict[int, dict | None]:
    """``{page number: raw verdict}`` for every page, 1-based. Never raises.

    The RAW answer, because `triage_pages` collapses it to "is this a drawing" and throws
    `parts_drawn` away -- and that count is the only independent opinion anything has
    about how many parts a page draws. The splitter measures ink; a wrong split is
    unrecoverable, because every lane after it reads the crop and the model never sees the
    whole sheet again.
    """
    out: dict[int, dict | None] = {}
    for index, page in enumerate(pages or [], start=1):
        out[index] = await triage_page(page)
    return out


def screen_pages(verdicts: dict[int, dict | None]) -> set[int]:
    """The pages the model SAW to be screenshots of a program's window, 1-based.

    MEASURED 2026-10-21 on a customer sheet (a plate; pages 2-4 are the CAD
    program's `パターン作図` dialog). The text test (`software_screen_pages`) reads the
    per-page document-lane markdown, which varies run to run -- one run set the pages
    aside, the next modelled them as three extra bodies and an invalid arc. A page is what
    it is on sight, so the look answers it instead of the text's luck.
    """
    return {
        int(page) for page, v in (verdicts or {}).items()
        if v and str(v.get("kind") or "") == "software_screen"
    }


def drawing_map(verdicts: dict[int, dict | None]) -> dict[int, bool | None]:
    """The is-it-a-drawing view of a set of verdicts."""
    return {page: is_a_drawing(v) for page, v in (verdicts or {}).items()}


#: The drawn-shape vocabulary the model answers in, mapped to the taxonomy the pipeline
#: branches on. Deliberately NOT the same words -- the model is asked what it sees, and
#: the translation is ours to own. `other` maps to nothing, never to a guess.
_SHAPE_TO_FAMILY = {
    "flat_plate": "plate",
    "disk": "disk",
    "shaft": "shaft",
    "bent_sheet": "sheet_metal_bend",
    "l_bracket": "l_profile",
    "box_or_tray": "tray",
}


def family_map(verdicts: dict[int, dict | None]) -> dict[int, str | None]:
    """``{page: PartFamily value}`` from what the model SAW, ``None`` for no opinion."""
    out: dict[int, str | None] = {}
    for page, verdict in (verdicts or {}).items():
        shape = str((verdict or {}).get("shape") or "").strip().lower()
        out[page] = _SHAPE_TO_FAMILY.get(shape)
    return out


def parts_drawn_map(verdicts: dict[int, dict | None]) -> dict[int, int | None]:
    """The how-many-parts view. ``None`` where nothing looked or it did not say."""
    out: dict[int, int | None] = {}
    for page, verdict in (verdicts or {}).items():
        if not verdict:
            out[page] = None
            continue
        try:
            out[page] = int(verdict.get("parts_drawn"))
        except (TypeError, ValueError):
            out[page] = None
    return out


async def triage_pages(pages: list[Path]) -> dict[int, bool | None]:
    """``{page number: is a drawing}`` for every page, 1-based. Never raises."""
    return drawing_map(await triage_pages_verdicts(pages))
