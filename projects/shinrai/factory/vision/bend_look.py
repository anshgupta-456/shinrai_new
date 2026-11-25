"""Is this part formed, and what are its flanges? A small question, answered by looking.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

WHY A LOOK. A bent plate is drawn as a flat plan view plus a side view of its bent flanges, and
each flange height is a number in the side view. The OCR does not reliably carry it, and the
text-pattern bend repair finds no leg to use -- so the part comes back flat. Observed: the part's sidecar OCR held one dimension and a garbled flange number.

THE SIZE OF THE QUESTION is the design, as in `page_triage` and `page_extents`: asked for a whole
model the vision model has many ways to answer wrongly; asked for a few numbers and choices it
answers a few numbers and choices. Per flange: which EDGE of the plan view it is bent from, its
PRINTED height, which way it goes and its printed angle -- and, for two flanges, whether they go
the same way (a channel) or opposite ways (a Z). It used to ask for exactly ONE flange, so every
formed part this look saw became an L; nothing in the question now names a shape, and the kernel
builds whatever section the flanges make (`factory_kernel.sheet_form`).

WHAT THIS DOES NOT DO. It does not build anything and it does not decide anything. The answer is
a set of facts handed to `factory_kernel.bend_build`, which validates them against the plate they
describe and builds the bracket arithmetically. A model that guesses a flange the plate cannot have
gets a refusal, and the flat plate stays. Every use of this answer is recorded in the IR
(`metadata.bend_read_by_model`) and put to the operator, because a number read by a model off a
drawing is not a number read by OCR.

FAIL-SOFT. Every failure is ``None``: no endpoint, a timeout, an unreadable answer. The part is
then exactly what it was before this module existed.
"""
from __future__ import annotations

import base64
import io
import json
import os
import re
from pathlib import Path

_EDGES = ["top", "bottom", "left", "right"]

_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["is_formed", "flanges", "flanges_bend"],
    "properties": {
        "is_formed": {"type": "boolean"},
        "flanges": {
            "type": "array",
            "maxItems": 4,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["edge", "height_mm", "bent", "angle_deg"],
                "properties": {
                    "edge": {"type": "string", "enum": _EDGES},
                    "height_mm": {"type": ["number", "null"]},
                    "bent": {"type": "string", "enum": ["toward_viewer", "away_from_viewer", "unknown"]},
                    "angle_deg": {"type": ["number", "null"]},
                },
            },
        },
        "flanges_bend": {"type": "string", "enum": ["same_side", "opposite_sides", "unknown"]},
    },
}

_PROMPT = (
    "This page draws ONE part. Say whether it is FORMED from flat sheet (bent along one or more "
    "edges), and if so describe each bent flange from the PRINTED dimensions. Do not estimate.\n\n"
    "is_formed: true only if the drawing shows bent flanges or legs (an L, U/コ, Z or hat-shaped side "
    "view, a bend line, 曲げ). A flat plate, strip or disk with holes is NOT formed.\n"
    "flanges: one entry per bent flange. Look at the largest flat view of the part (the plan or "
    "developed view); edge is the side of that view the flange is bent up from: top, bottom, left "
    "or right. height_mm is the printed height of that flange as written in the side or front view "
    "(null if you cannot read it). bent is toward_viewer if the flange comes up out of the page "
    "toward you, away_from_viewer if it goes back behind the page, unknown if you cannot tell. "
    "angle_deg is the angle printed between the flange and the flat face (90 for a square bend), "
    "null if no angle is printed.\n"
    "flanges_bend: with two flanges, same_side if both go the same way (a channel, U or コ shape), "
    "opposite_sides if one goes up and the other down (a Z or step shape); unknown otherwise.\n"
    "If the part is not formed, return an empty flanges list and flanges_bend unknown."
)

#: One page, one small question.
TIMEOUT_S = float(os.environ.get("FACTORY_BEND_LOOK_TIMEOUT", "120"))


def bend_look_enabled() -> bool:
    """On by default; ``FACTORY_BEND_LOOK=0`` restores the text-only bend handling."""
    from factory_kernel.switches import switch_on

    return switch_on("FACTORY_BEND_LOOK", default=True)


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


def _positive(value: object) -> float | None:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    return v if 0.0 < v < float("inf") else None


def _bend_from_included(value: object) -> float:
    """The bend angle from flat, from the INCLUDED angle a drawing prints (90 stays 90)."""
    a = _positive(value)
    if a is None or not (0.0 < a < 180.0):
        return 90.0
    return 180.0 - a


def _legacy_answer(data: dict) -> dict | None:
    """The one-flange answer this look used to ask for, read the same way it always was."""
    flange = _positive(data.get("flange_height_mm"))
    edge = str(data.get("flange_runs_along") or "")
    if flange is None or edge not in ("horizontal_edge", "vertical_edge"):
        return None
    angle = 90.0
    try:
        raw = data.get("bend_angle_deg")
        if raw is not None and 0.0 < float(raw) <= 180.0:
            angle = float(raw)
    except (TypeError, ValueError):
        pass
    side = "bottom" if edge == "horizontal_edge" else "left"
    return {
        "flanges": [{"edge": side, "height": flange, "angle_deg": angle, "side": "up"}],
        "direction_assumed": True,
        "flange_height": flange, "runs_along": edge, "angle_deg": angle,
    }


def clean_answer(data: object) -> dict | None:
    """The answer as plain facts, or ``None`` when it does not describe a usable bend.

    Pure and model-free, so it is tested without one. ``{"flanges": [{"edge", "height",
    "angle_deg" (from flat), "side" ("up" = toward the viewer)}], "direction_assumed": bool}``;
    a one-flange answer also carries the older ``flange_height`` / ``runs_along`` / ``angle_deg``.
    A flange without a readable positive height is left out; an answer with none is ``None`` --
    the caller then has nothing to build and leaves the part alone. Which way a flange bends is
    taken from the flange, else from ``flanges_bend`` against the first flange, else assumed
    toward the viewer and SAID so (``direction_assumed``).
    """
    if not isinstance(data, dict) or data.get("is_formed") is not True:
        return None
    if "flanges" not in data:
        return _legacy_answer(data)
    raw = data.get("flanges")
    if not isinstance(raw, list):
        return None
    flanges: list[dict] = []
    known: list[str | None] = []
    for f in raw:
        if not isinstance(f, dict):
            continue
        edge = str(f.get("edge") or "")
        height = _positive(f.get("height_mm"))
        if edge not in _EDGES or height is None or any(x["edge"] == edge for x in flanges):
            continue
        flanges.append({"edge": edge, "height": height, "angle_deg": _bend_from_included(f.get("angle_deg")),
                        "side": "up"})
        bent = str(f.get("bent") or "")
        known.append({"toward_viewer": "up", "away_from_viewer": "down"}.get(bent))
    if not flanges:
        return None
    assumed = False
    relation = str(data.get("flanges_bend") or "")
    first = known[0]
    if first is None:
        first, assumed = "up", True
    flanges[0]["side"] = first
    for i in range(1, len(flanges)):
        if known[i] is not None:
            flanges[i]["side"] = known[i]
        elif relation in ("same_side", "opposite_sides"):
            flanges[i]["side"] = first if relation == "same_side" else ("down" if first == "up" else "up")
        else:
            flanges[i]["side"], assumed = first, True
    out: dict = {"flanges": flanges, "direction_assumed": assumed}
    if len(flanges) == 1:
        f = flanges[0]
        out.update({
            "flange_height": f["height"],
            "runs_along": "horizontal_edge" if f["edge"] in ("top", "bottom") else "vertical_edge",
            "angle_deg": f["angle_deg"],
        })
    return out


#: Words by which a sheet names a section with MORE than one bend. The look may say how many
#: flanges it sees; these say the drawing agrees.
_MULTI_BEND_FORM = re.compile(
    r"Z\s*曲げ|Ｚ\s*曲げ|U\s*曲げ|Ｕ\s*曲げ|コ\s*の?\s*字|ハット|チャンネル|溝形|"
    r"\bZ[- ]?(?:bend|section|profile)|\bU[- ]?(?:bend|section|profile)|\bhat\b|\bchannel\b",
    re.IGNORECASE,
)
#: Which flange stands for the part when only one is believed: the plan's bottom edge first -- the
#: frame `engineering_parser.bracket_details` reads the bracket's other views in -- then left.
_EDGE_PREFERENCE = ("bottom", "left", "top", "right")


def corroborated_flanges(flanges: list[dict], text: str) -> tuple[list[dict], dict | None]:
    """The flanges to build, and a note when some were not believed.

    MEASURED 2026-11-24 on a live sheet (two strips and a bracket): asked for every flange, the
    model listed the bracket's ONE 25 mm flange twice -- top bent down, bottom bent up -- once for
    each view the flange appears in, and the bracket was built as a Z. Numbers cannot tell that
    from a real Z (both flanges are the same height on opposite edges), the sheet's words can: a
    drawing of a Z or a channel says so (`Z曲げ`, `コの字`, `channel`). So more than one flange is
    built only when the text names a multi-bend form; otherwise ONE is kept -- the one the old
    one-flange question would have produced -- and the record says how many were seen.
    """
    if len(flanges) <= 1 or _MULTI_BEND_FORM.search(text or ""):
        return flanges, None
    rank = {e: i for i, e in enumerate(_EDGE_PREFERENCE)}
    keep = min(flanges, key=lambda f: rank.get(str(f.get("edge")), len(rank)))
    return [keep], {"flanges_seen": len(flanges), "kept": 1, "why": "no multi-bend form named on the sheet"}


def flanges_of(facts: dict) -> list[dict]:
    """The flange list of a cleaned answer, including one in the older one-flange shape."""
    if isinstance(facts.get("flanges"), list) and facts["flanges"]:
        return [dict(f) for f in facts["flanges"]]
    edge = {"horizontal_edge": "bottom", "vertical_edge": "left"}.get(str(facts.get("runs_along") or ""))
    if edge is None or facts.get("flange_height") is None:
        return []
    return [{"edge": edge, "height": float(facts["flange_height"]),
             "angle_deg": float(facts.get("angle_deg") or 90.0), "side": "up"}]


async def ask_bend_structure(png: Path) -> dict | None:
    """What the page says about the part's bend, or ``None`` (formed-not, unreadable, down)."""
    try:
        import httpx

        from extract_sketch_qwen9b import DEFAULT_QWEN9B_MODEL, DEFAULT_QWEN9B_URL

        base = (DEFAULT_QWEN9B_URL or "").rstrip("/")
        img = _b64(png)
        if not base or img is None:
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
                "json_schema": {"name": "bend_look", "strict": True, "schema": _SCHEMA},
            },
        }
        headers = {}
        try:
            from factory_vlm_spark import openai_auth_headers

            headers = openai_auth_headers() or {}
        except Exception:  # noqa: BLE001
            headers = {}
        async with httpx.AsyncClient(timeout=TIMEOUT_S) as client:
            resp = await client.post(f"{base}/chat/completions", json=body, headers=headers)
        if resp.status_code >= 400:
            return None
        content = resp.json()["choices"][0]["message"].get("content") or ""
        return clean_answer(json.loads(content))
    except Exception:  # noqa: BLE001 -- a page nobody could look at abstains
        return None


# ---- a bar drawn by its cross-section ---------------------------------------------------------------
#
# WHY A SECOND QUESTION. The flange question is about a PLAN view: which edge of the flat part is bent
# up. A long bent bar is not drawn that way -- it is drawn by its small cross-section (an L, a Z) and
# its length (`ℓ=2582`, or a chain of numbers along a face view). MEASURED 2026-11-24 on KS-452 page 3:
# the OCR garbled `t3.2 L曲げ` and `ℓ=2582`, the reader built the L's OUTLINE as a 3.2 mm flat plate,
# and the flange question never applied. Asked about the section, the model answered every field
# right; on page 2, where a tiny Z sketch shares the page with an L bracket, it called the section an
# "L" while listing three legs. So the answer is built only when it AGREES WITH ITSELF.
#
# DIRECTIONS, NOT TURNS. The model says which way each leg runs on the page (down, right, ...); the
# bends are computed from consecutive directions here. Asking for "left/right turns" asks the model to
# do geometry; asking where a line goes asks it to look.

_DIRECTIONS = {
    "up": (0.0, 1.0), "down": (0.0, -1.0), "left": (-1.0, 0.0), "right": (1.0, 0.0),
    "up_left": (-1.0, 1.0), "up_right": (1.0, 1.0), "down_left": (-1.0, -1.0), "down_right": (1.0, -1.0),
}
#: The bend pattern each letter allows: count of bends and their relative signs (+1 same as the
#: first bend, -1 opposite). ``other`` allows any walk.
_LETTER_BENDS = {"L": [1], "U": [1, 1], "Z": [1, -1], "hat": [1, -1, -1, 1]}
#: A chain this long is trusted for the length; a shorter one is usually an abbreviated pattern
#: (`31 420 '' '' 31`, the ditto marks dropped) and loses to a single printed number.
CHAIN_TRUSTED_TERMS = 5

_SECTION_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["is_formed_bar", "looks_like", "thickness_mm", "length_mm", "length_chain_mm", "legs"],
    "properties": {
        "is_formed_bar": {"type": "boolean"},
        "looks_like": {"type": "string", "enum": ["L", "Z", "U", "hat", "other"]},
        "thickness_mm": {"type": ["number", "null"]},
        "length_mm": {"type": ["number", "null"]},
        "length_chain_mm": {"type": "array", "maxItems": 30, "items": {"type": "number"}},
        "legs": {"type": "array", "maxItems": 6, "items": {
            "type": "object", "additionalProperties": False, "required": ["length_mm", "runs"],
            "properties": {"length_mm": {"type": ["number", "null"]},
                           "runs": {"type": "string", "enum": list(_DIRECTIONS)}}}},
    },
}

_SECTION_PROMPT = (
    "Look for a BENT BAR on this page: a part drawn by its small cross-section (an outline shaped like "
    "the letter L, Z, U or a hat, drawn with two close parallel lines) together with the bar's length "
    "(often written ℓ=, or as the total of a chain of numbers along a long face view). Read only PRINTED "
    "numbers. If the page draws several parts, describe the longest bent bar.\n"
    "is_formed_bar: true only if such a cross-section is drawn.\n"
    "looks_like: which letter the cross-section outline looks like.\n"
    "thickness_mm: the sheet thickness printed (t3.2 means 3.2), else null.\n"
    "length_mm: the bar's length ONLY if it is printed as one number (like ℓ=2582); otherwise null.\n"
    "length_chain_mm: if the length is given as a chain of numbers along the bar's long face view, every "
    "number of that chain from one end to the other, in order; otherwise an empty list.\n"
    "legs: the straight legs of the cross-section in order. Start at the free end of the section that is "
    "HIGHEST on the page and walk along the section to the other free end. For each leg: length_mm = the "
    "printed dimension written beside THAT leg, runs = the direction you move on the page along that leg "
    "while walking (up, down, left, right, or a diagonal).\n"
    "If no bent bar is drawn: is_formed_bar false, looks_like other, nulls and empty lists."
)


def section_look_enabled() -> bool:
    """On by default; ``FACTORY_SECTION_LOOK=0`` never asks the section question."""
    from factory_kernel.switches import switch_on

    return switch_on("FACTORY_SECTION_LOOK", default=True)


def _heading(direction: str) -> float | None:
    import math

    d = _DIRECTIONS.get(direction)
    return None if d is None else math.degrees(math.atan2(d[1], d[0]))


def clean_section(data: object) -> dict | None:
    """The section answer as buildable facts, or ``None`` when it is not one consistent bar.

    ``{"legs", "turns_deg", "start_deg", "thickness", "length", "length_from", "looks_like"}``.
    Refused: a part that is not a bar, fewer than two legs, a leg with no printed length, two legs
    running the same way (no bend), no thickness, no length -- and a letter that disagrees with the
    walk (an "L" with three legs, a "Z" whose bends go the same way).
    """
    if not isinstance(data, dict) or data.get("is_formed_bar") is not True:
        return None
    raw = data.get("legs")
    if not isinstance(raw, list) or len(raw) < 2:
        return None
    legs: list[float] = []
    heads: list[float] = []
    for leg in raw:
        if not isinstance(leg, dict):
            return None
        length = _positive(leg.get("length_mm"))
        head = _heading(str(leg.get("runs") or ""))
        if length is None or head is None:
            return None
        legs.append(length)
        heads.append(head)
    turns: list[float] = []
    for a, b in zip(heads, heads[1:]):
        d = (b - a + 180.0) % 360.0 - 180.0
        if d == -180.0:
            d = 180.0
        if abs(d) < 1e-9:
            return None                                   # two legs the same way: no bend between
        turns.append(round(d, 6))
    letter = str(data.get("looks_like") or "other")
    pattern = _LETTER_BENDS.get(letter)
    if pattern is not None:
        if len(pattern) != len(turns):
            return None
        sign0 = 1.0 if turns[0] > 0 else -1.0
        if any((1.0 if t > 0 else -1.0) != sign0 * s for t, s in zip(turns, pattern)):
            return None
    thickness = _positive(data.get("thickness_mm"))
    if thickness is None:
        return None
    found = _bar_length(data)
    if found is None:
        return None
    length, source = found
    return {"legs": legs, "turns_deg": turns, "start_deg": round(heads[0], 6), "thickness": thickness,
            "length": length, "length_from": source, "looks_like": letter}


def _bar_length(data: dict) -> tuple[float, str] | None:
    """The bar's length and where it came from (``chain`` / ``printed``), or ``None``."""
    printed = _positive(data.get("length_mm"))
    chain = [v for v in (data.get("length_chain_mm") or []) if _positive(v) is not None]
    chain_sum = float(sum(float(v) for v in chain)) if chain else None
    if chain_sum is not None and len(chain) >= CHAIN_TRUSTED_TERMS:
        length, source = chain_sum, "chain"
        if printed is not None and abs(printed - chain_sum) <= 0.005 * chain_sum:
            source = "printed"
    elif printed is not None:
        length, source = printed, "printed"
    else:
        return None
    return round(length, 3), source


# ---- every bent part on the page, as a list ------------------------------------------------------------
#
# MEASURED 2026-11-25 on KS-452 page 2, which draws an L bracket x4 above a Z bar x1: asked for "the
# longest bar", the model mixed the two (an "L" with three legs); asked to LIST every bent part, never
# mixing one part's numbers with another's, it separated them and called the second a "Z" whose walk
# agrees with its letter. So the page is asked for its bars, each is checked on its own, and the longest
# one that is a consistent bar is the part.

_BAR_ITEM = {
    "type": "object",
    "additionalProperties": False,
    "required": ["looks_like", "quantity", "page_band", "thickness_mm", "length_mm", "length_chain_mm", "legs"],
    "properties": {
        "looks_like": {"type": "string", "enum": ["L", "Z", "U", "hat", "other"]},
        "quantity": {"type": ["integer", "null"]},
        "page_band": {"type": "string", "enum": ["top", "upper_middle", "middle", "lower_middle", "bottom"]},
        "thickness_mm": {"type": ["number", "null"]},
        "length_mm": {"type": ["number", "null"]},
        "length_chain_mm": {"type": "array", "maxItems": 30, "items": {"type": "number"}},
        "legs": {"type": "array", "maxItems": 6, "items": {
            "type": "object", "additionalProperties": False, "required": ["length_mm", "runs"],
            "properties": {"length_mm": {"type": ["number", "null"]},
                           "runs": {"type": "string", "enum": list(_DIRECTIONS)}}}},
    },
}
_BARS_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["bars"],
    "properties": {"bars": {"type": "array", "maxItems": 4, "items": _BAR_ITEM}},
}
_BARS_PROMPT = (
    "This page may draw SEVERAL bent sheet-metal parts, each introduced by its own note line (like "
    "'t3.2 Z曲げ' or 't2.3 L曲げ') and quantity (x4, x1). List EACH bent part separately, never mixing the "
    "numbers of one part with another. Read only PRINTED numbers.\n"
    "For each part: looks_like = the letter its cross-section outline looks like (its note line often names "
    "it: L曲げ is an L, Z曲げ a Z); quantity = the printed count (x4 -> 4); page_band = where on the page it is "
    "drawn; thickness_mm = its t (t3.2 -> 3.2); length_mm = its length only if printed as one number "
    "(ℓ=2582), else null; length_chain_mm = if its length is a chain of numbers along a long face view, "
    "every number of the chain in order, else empty; legs = the straight legs of ITS cross-section, starting "
    "at the free end HIGHEST on the page and walking to the other free end, each with the printed dimension "
    "written beside that leg and the direction you move on the page along it.\n"
    "If no bent part is drawn, return an empty list."
)


def clean_bars(data: object) -> list[dict]:
    """Every listed part that is one consistent bar (`clean_section` on each), with its quantity."""
    if not isinstance(data, dict) or not isinstance(data.get("bars"), list):
        return []
    out = []
    for item in data["bars"]:
        if not isinstance(item, dict):
            continue
        facts = clean_section({**item, "is_formed_bar": True})
        if facts is not None:
            facts["quantity"] = item.get("quantity")
            facts["page_band"] = item.get("page_band")
            out.append(facts)
    return out


def choose_bar(bars: list[dict]) -> dict | None:
    """The part a page's bars stand for: the longest one."""
    return max(bars, key=lambda b: float(b.get("length") or 0)) if bars else None


# ---- one leg read twice, and the section's two faces ------------------------------------------------------
#
# A formed section is often dimensioned on BOTH faces. MEASURED on KS-452 page 2's Z: the model gave the
# lower leg 125 and the upper 128.2 -- the upper leg's two faces, 3.2 apart -- and, listing the section's
# numbers in page order, read the lower `70` as `170`. Two columns of one section's numbers must agree:
# each row differs by the sheet's thickness, and both columns add up to the same height. That is enough to
# correct ONE misread (both checks must name the same value) and to take each leg's OUTSIDE extent (the
# larger of its two faces), which is what a leg length means here (`sheet_form`).

_PAIR_MM = 0.15
_SECTION_NUMBERS_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["numbers"],
    "properties": {"numbers": {"type": "array", "maxItems": 12, "items": {
        "type": "object", "additionalProperties": False, "required": ["value", "side", "measures"],
        "properties": {"value": {"type": "number"},
                       "side": {"type": "string", "enum": ["left", "right", "above", "below"]},
                       "measures": {"type": "string", "enum": ["vertical", "horizontal"]}}}}},
}


def _section_numbers_prompt(facts: dict) -> str:
    return (
        f"This page draws a bent bar whose small cross-section sketch is shaped like the letter "
        f"{facts.get('looks_like') or 'L'}. List every number printed around THAT small sketch (not the long face "
        "view, not the note lines), ordered from the TOP of the page to the BOTTOM. For each: value; side = "
        "which side of the sketch it is written on; measures = whether its dimension line runs vertically or "
        "horizontally."
    )


def _leg_axis(turn_heads: list[float], i: int) -> str:
    h = turn_heads[i] % 180.0
    return "vertical" if abs(h - 90.0) < 1e-6 else ("horizontal" if h < 1e-6 or abs(h - 180.0) < 1e-6 else "")


def _headings(facts: dict) -> list[float]:
    out = [float(facts.get("start_deg") or 0.0)]
    for t in facts.get("turns_deg") or []:
        out.append(out[-1] + float(t))
    return out


def parallel_duplicate(facts: dict | None) -> bool:
    """Two legs running the same axis whose lengths differ by exactly the thickness: one leg read twice."""
    if not facts:
        return False
    heads = _headings(facts)
    legs = [float(v) for v in facts.get("legs") or []]
    t = float(facts.get("thickness") or 0)
    for i in range(len(legs)):
        for j in range(i + 1, len(legs)):
            ai, aj = _leg_axis(heads, i), _leg_axis(heads, j)
            if ai and ai == aj and abs(abs(legs[i] - legs[j]) - t) <= _PAIR_MM:
                return True
    return False


def _section_extents(facts: dict, legs: list[float]) -> tuple[float, float] | None:
    """The width and height of the section ``legs`` make with ``facts``'s bends (sharp corners)."""
    from factory_kernel import sheet_form

    sec = sheet_form.make_section(legs, facts.get("turns_deg") or [], float(facts.get("thickness") or 0), 0.0,
                                  float(facts.get("start_deg") or 0.0))
    if sec is None:
        return None
    pts = sheet_form.outline(sec)
    return (max(p[0] for p in pts) - min(p[0] for p in pts), max(p[1] for p in pts) - min(p[1] for p in pts))


def reconcile_two_sided(numbers: object, facts: dict, *, face_total: float | None = None) -> dict | None:
    """``facts`` with its parallel legs replaced by what the section's two dimensioned faces say, or ``None``.

    For the legs that run vertically: the vertical numbers on the left and on the right, each in page
    order (top first), are the same legs measured on the two faces. Every row must differ by the
    thickness and both columns add to one height. One row that fails may be corrected -- in either
    column, to the value that makes the totals equal and still pairs with its partner -- and when both
    columns could be the misread one (measured: they usually can), the section that ``face_total`` (the
    long face view's own height chain) says is the right height decides; without it, nothing is
    corrected. Each leg gets its outside extent (the larger face). Horizontal legs work the same way
    with the numbers above and below.
    """
    if not isinstance(numbers, dict) or not isinstance(numbers.get("numbers"), list):
        return None
    t = float(facts.get("thickness") or 0)
    legs = [float(v) for v in facts.get("legs") or []]
    heads = _headings(facts)
    if t <= 0 or len(legs) < 2:
        return None
    import math

    # where each leg sits on the page, walking with the model's own lengths
    pos, at = [], (0.0, 0.0)
    for length, h in zip(legs, heads):
        d = (math.cos(math.radians(h)), math.sin(math.radians(h)))
        end = (at[0] + d[0] * length, at[1] + d[1] * length)
        pos.append(((at[0] + end[0]) / 2.0, (at[1] + end[1]) / 2.0))
        at = end
    # Every way the section's numbers can be read consistently, as candidate leg lists.
    candidates: list[list[float]] = [list(legs)]
    for axis, sides, key in (("vertical", ("left", "right"), 1), ("horizontal", ("above", "below"), 0)):
        idx = [i for i in range(len(legs)) if _leg_axis(heads, i) == axis]
        if len(idx) < 2:
            continue
        cols = [[float(n["value"]) for n in numbers["numbers"]
                 if isinstance(n, dict) and n.get("side") == side and n.get("measures") == axis
                 and _positive(n.get("value")) is not None] for side in sides]
        a, b = cols
        if len(a) != len(idx) or len(b) != len(idx):
            return None
        bad = [r for r in range(len(a)) if abs(abs(a[r] - b[r]) - t) > _PAIR_MM]
        if len(bad) > 1:
            return None
        readings: list[tuple[list[float], list[float]]] = []
        if bad:
            r = bad[0]
            for which in (0, 1):
                col, other = ([list(a), list(b)][which], [list(a), list(b)][1 - which])
                want = sum(other) - (sum(col) - col[r])          # what makes the two totals equal
                if want > 0 and abs(abs(want - other[r]) - t) <= _PAIR_MM:
                    col[r] = want
                    readings.append((col, other))
        elif abs(sum(a) - sum(b)) <= 2 * _PAIR_MM:
            readings.append((a, b))
        if not readings:
            return None
        # rows run top to bottom (vertical) / left to right (horizontal) -- order the legs the same way
        order = sorted(idx, key=lambda i: -pos[i][key] if key == 1 else pos[i][key])
        grown: list[list[float]] = []
        for base in candidates:
            for col, other in readings:
                leg_list = list(base)
                for leg_i, x, y in zip(order, col, other):
                    leg_list[leg_i] = round(max(x, y), 3)
                grown.append(leg_list)
        candidates = grown
    if len(candidates) > 1:
        if face_total is None:
            return None
        fits = []
        for cand in candidates:
            ext = _section_extents(facts, cand)
            if ext is not None and min(abs(ext[0] - face_total), abs(ext[1] - face_total)) <= _MATCH_MM:
                fits.append(cand)
        if len(fits) != 1:
            return None
        candidates = fits
    return {**facts, "legs": candidates[0], "legs_from": "two_sided"}


# ---- when the walk is not readable, the letter and the printed numbers are --------------------------------
#
# MEASURED 2026-11-25 on KS-452 page 2 with the list-of-bars question (twice, the same answer): the Z's
# walk came back "down 125, up 128.2, down 66.8" -- a U-turn with no web, refused -- while its letter, its
# thickness, its length chain, the numbers around its section and the face view's height were read the
# same way every time. The letter already says how the section bends; only the leg lengths are missing,
# and those are the printed numbers. So the section is the letter's own walk, each leg's length read from
# the numbers on its axis: one leg on an axis takes that axis's numbers (two faces of it at most, the
# outside one kept); two or more legs on an axis must be STACKED along it, so the numbers on each side
# are the same legs in page order, and the two-face rules above settle them (`reconcile_two_sided`).
# Legs side by side on one axis (a U's walls) cannot be told apart from numbers -- nothing is built.

#: The letter's walk: the direction each leg runs, in order (a mirror image is the same bar turned over).
_LETTER_WALKS = {"L": [-90.0, 0.0], "U": [-90.0, 0.0, 90.0], "Z": [90.0, 0.0, 90.0],
                 "hat": [0.0, 90.0, 0.0, -90.0, 0.0]}


def section_from_numbers(letter: str, numbers: object, *, thickness: float, length: float,
                         face_total: float | None = None) -> dict | None:
    """The section a named letter makes with the numbers printed around it, or ``None``.

    ``facts`` like `clean_section`'s, with ``legs_from: "letter_and_numbers"``. Refused: a letter
    with no walk, an axis whose numbers are more than one leg's two faces, an axis with no number,
    parallel legs side by side, and anything `reconcile_two_sided` cannot settle.
    """
    import math

    heads = _LETTER_WALKS.get(letter)
    if heads is None or not isinstance(numbers, dict) or not isinstance(numbers.get("numbers"), list):
        return None
    t = float(thickness or 0)
    if t <= 0 or not length or length <= 0:
        return None
    turns = [round((b - a + 180.0) % 360.0 - 180.0, 6) for a, b in zip(heads, heads[1:])]
    facts = {"legs": [1.0] * len(heads), "turns_deg": turns, "start_deg": heads[0], "thickness": t,
             "length": round(float(length), 3), "looks_like": letter}
    # where each leg lies along its own axis, walking with unit legs
    spans, at = [], (0.0, 0.0)
    for h in heads:
        d = (round(math.cos(math.radians(h)), 9), round(math.sin(math.radians(h)), 9))
        end = (at[0] + d[0], at[1] + d[1])
        spans.append((at, end))
        at = end
    for axis in ("vertical", "horizontal"):
        idx = [i for i in range(len(heads)) if _leg_axis(heads, i) == axis]
        vals = [float(n["value"]) for n in numbers["numbers"]
                if isinstance(n, dict) and n.get("measures") == axis and _positive(n.get("value")) is not None]
        if len(idx) == 1:
            if not vals or len(vals) > 2 or max(vals) - min(vals) > t + _PAIR_MM:
                return None
            facts["legs"][idx[0]] = round(max(vals), 3)
        elif len(idx) > 1:
            k = 1 if axis == "vertical" else 0
            ranges = sorted((min(spans[i][0][k], spans[i][1][k]), max(spans[i][0][k], spans[i][1][k])) for i in idx)
            if any(lo < prev_hi - 1e-9 for (_, prev_hi), (lo, _) in zip(ranges, ranges[1:])):
                return None                               # side by side: the numbers cannot say which is which
    fixed = reconcile_two_sided(numbers, facts, face_total=face_total)   # sets every stacked axis, or None
    return None if fixed is None else {**fixed, "legs_from": "letter_and_numbers"}


async def _from_letter_and_numbers(png: Path, answer: object) -> dict | None:
    """The longest listed part with a letter, thickness and length, built from its printed numbers."""
    listed = answer.get("bars") if isinstance(answer, dict) else None
    items = []
    for item in listed if isinstance(listed, list) else []:
        if not isinstance(item, dict) or str(item.get("looks_like")) not in _LETTER_WALKS:
            continue
        thickness, found = _positive(item.get("thickness_mm")), _bar_length(item)
        if thickness is not None and found is not None:
            items.append((found[0], found[1], thickness, item))
    if not items:
        return None
    length, source, thickness, item = max(items, key=lambda x: x[0])
    letter = str(item["looks_like"])
    numbers = await ask_section_numbers(png, {"looks_like": letter})
    face_total = await ask_face_across(png, {"length": length})
    facts = section_from_numbers(letter, numbers, thickness=thickness, length=length, face_total=face_total)
    if facts is None:
        return None
    return {**facts, "length_from": source, "quantity": item.get("quantity"), "page_band": item.get("page_band")}


async def ask_face_across(png: Path, facts: dict) -> float | None:
    """The total of the numbers printed ACROSS the bar's long face view (its height), or ``None``.

    MEASURED 2026-11-25: KS-452 page 2 -> 20 + 49 + 56 + 70 = 195 (the Z's height), page 3 -> 53.5 + 13 =
    66.5 (the face of its 66.5 leg). Used only to decide between two readings of the section.
    """
    prompt = (
        f"This page draws a bent bar {float(facts.get('length') or 0):g} mm long as a long, thin face view (a long "
        "rectangle with holes). Beside one SHORT end of that rectangle, numbers are printed one above the "
        "other, measuring ACROSS the rectangle (its height, not its length). List those numbers from top to "
        "bottom. Empty list if none."
    )
    schema = {"type": "object", "additionalProperties": False, "required": ["across_chain_mm"],
              "properties": {"across_chain_mm": {"type": "array", "maxItems": 10, "items": {"type": "number"}}}}
    answer = await _ask_json(png, prompt, schema, "face_across", 200)
    vals = [float(v) for v in ((answer or {}).get("across_chain_mm") or []) if _positive(v) is not None]
    return round(sum(vals), 3) if vals else None


async def ask_section_numbers(png: Path, facts: dict) -> dict | None:
    """The numbers printed around the bar's section sketch, in page order, or ``None``."""
    return await _ask_json(png, _section_numbers_prompt(facts), _SECTION_NUMBERS_SCHEMA, "section_numbers", 400)


async def _ask_json(png: Path, prompt: str, schema: dict, name: str, max_tokens: int) -> dict | None:
    """One small structured question about one page image; the raw answer, or ``None``."""
    try:
        import httpx

        from extract_sketch_qwen9b import DEFAULT_QWEN9B_MODEL, DEFAULT_QWEN9B_URL

        base = (DEFAULT_QWEN9B_URL or "").rstrip("/")
        img = _b64(png)
        if not base or img is None:
            return None
        body = {
            "model": DEFAULT_QWEN9B_MODEL, "temperature": 0.0, "max_tokens": max_tokens,
            "messages": [{"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img}"}},
                {"type": "text", "text": prompt},
            ]}],
            "response_format": {"type": "json_schema", "json_schema": {"name": name, "strict": True, "schema": schema}},
        }
        headers = {}
        try:
            from factory_vlm_spark import openai_auth_headers

            headers = openai_auth_headers() or {}
        except Exception:  # noqa: BLE001
            headers = {}
        async with httpx.AsyncClient(timeout=TIMEOUT_S) as client:
            resp = await client.post(f"{base}/chat/completions", json=body, headers=headers)
        if resp.status_code >= 400:
            return None
        return json.loads(resp.json()["choices"][0]["message"].get("content") or "")
    except Exception:  # noqa: BLE001 -- a page nobody could look at abstains
        return None


async def ask_section(png: Path) -> dict | None:
    """The bar a page draws by its cross-section, or ``None`` (none, inconsistent, unreadable, down).

    Asks for EVERY bent part on the page (`_BARS_PROMPT`) and returns the longest consistent bar;
    when none walks consistently, the longest named one is built from its letter and the numbers
    printed around its section (`section_from_numbers`).
    """
    answer = await _ask_json(png, _BARS_PROMPT, _BARS_SCHEMA, "bars", 1200)
    chosen = choose_bar(clean_bars(answer))
    if chosen is None:
        chosen = await _from_letter_and_numbers(png, answer)
    if chosen is not None:
        listed = answer.get("bars") if isinstance(answer, dict) else None
        chosen["bars_seen"] = len(listed) if isinstance(listed, list) else 0
    return chosen


async def _ask_one_bar(png: Path) -> dict | None:
    """The single-bar question this module asked first; kept for comparison runs."""
    try:
        import httpx

        from extract_sketch_qwen9b import DEFAULT_QWEN9B_MODEL, DEFAULT_QWEN9B_URL

        base = (DEFAULT_QWEN9B_URL or "").rstrip("/")
        img = _b64(png)
        if not base or img is None:
            return None
        body = {
            "model": DEFAULT_QWEN9B_MODEL,
            "temperature": 0.0,
            "max_tokens": 600,
            "messages": [{"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img}"}},
                {"type": "text", "text": _SECTION_PROMPT},
            ]}],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "section_look", "strict": True, "schema": _SECTION_SCHEMA},
            },
        }
        headers = {}
        try:
            from factory_vlm_spark import openai_auth_headers

            headers = openai_auth_headers() or {}
        except Exception:  # noqa: BLE001
            headers = {}
        async with httpx.AsyncClient(timeout=TIMEOUT_S) as client:
            resp = await client.post(f"{base}/chat/completions", json=body, headers=headers)
        if resp.status_code >= 400:
            return None
        content = resp.json()["choices"][0]["message"].get("content") or ""
        return clean_section(json.loads(content))
    except Exception:  # noqa: BLE001 -- a page nobody could look at abstains
        return None


# ---- the holes along a bar --------------------------------------------------------------------------
#
# A bar drawn by its section shows its holes in a long FACE view of one leg: their size, how far they sit
# from the bend and from the free edge, and a chain of numbers along the length. MEASURED 2026-11-25 on
# KS-452 page 3 (twice, same answer): every field right except the chain, read `31 420 x5 31` for the
# printed `31 420 '' '' '' '' '' 31` -- one ditto short. So the model READS, and the arithmetic is here:
# the hole count and the bar's own length decide what the chain is, and a chain that cannot produce
# exactly the stated count places nothing (the rule `factory_kernel.perimeter_holes` already lives by).

_BAR_HOLES_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["has_holes", "hole_diameter_mm", "hole_count", "face_width_mm",
                 "to_bend_edge_mm", "to_free_edge_mm", "positions_chain_mm"],
    "properties": {
        "has_holes": {"type": "boolean"},
        "hole_diameter_mm": {"type": ["number", "null"]},
        "hole_count": {"type": ["integer", "null"]},
        "face_width_mm": {"type": ["number", "null"]},
        "to_bend_edge_mm": {"type": ["number", "null"]},
        "to_free_edge_mm": {"type": ["number", "null"]},
        "positions_chain_mm": {"type": "array", "maxItems": 40, "items": {"type": "number"}},
    },
}

#: How far a printed number may sit from the one it should equal (a leg, a face, a bar length).
_MATCH_MM = 0.6


def _bar_holes_prompt(facts: dict) -> str:
    legs_txt = " and ".join(f"{float(v):g} mm" for v in facts["legs"])
    return (
        f"This page draws a bent bar: its cross-section has legs of {legs_txt}, and it is "
        f"{float(facts['length']):g} mm long. It may also draw a long face view of one leg with holes in it. "
        "Read only PRINTED numbers.\n"
        "has_holes: true only if holes are drawn along the bar.\n"
        "hole_diameter_mm: the printed hole size (5φ means 5).\n"
        "hole_count: how many holes are drawn along the bar.\n"
        "face_width_mm: the width of the face view the holes are drawn on (it equals one of the section's legs).\n"
        "to_bend_edge_mm: the printed distance across that face from the hole centres to the BEND edge (the "
        "edge drawn as a dashed line); to_free_edge_mm: to the other, free edge.\n"
        "positions_chain_mm: the chain of numbers along the bar locating the holes, from one end to the other. "
        "A ditto mark ('' or 〃) repeats the number before it: write the number again for every mark."
    )


def _hole_positions(chain: list[float], count: int, length: float) -> tuple[list[float], str] | None:
    """Hole centres along a bar from a printed chain, its hole count and its length -- or ``None``.

    ``chain`` runs end to end: the first and last terms are margins, the rest the gaps between holes.
    Used as read when it has one term more than there are holes and adds up to the bar; read as a
    margin + repeated pitch + margin pattern when that pattern, at the stated count, adds up to the bar
    (a chain with ditto marks the reader dropped). Anything else places nothing.
    """
    if count < 1 or len(chain) < 2:
        return None
    if len(chain) == count + 1 and abs(sum(chain) - length) <= _MATCH_MM:
        out, at = [], 0.0
        for gap in chain[:-1]:
            at += gap
            out.append(round(at, 3))
        return out, "chain"
    first, last, inner = chain[0], chain[-1], chain[1:-1]
    if count >= 2 and inner and all(abs(v - inner[0]) <= 1e-6 for v in inner):
        pitch = inner[0]
        if abs(first + (count - 1) * pitch + last - length) <= _MATCH_MM:
            return [round(first + i * pitch, 3) for i in range(count)], "margin_pitch"
    if count == 1 and len(chain) == 2 and abs(sum(chain) - length) <= _MATCH_MM:
        return [round(first, 3)], "chain"
    return None


def clean_bar_holes(data: object, facts: dict) -> dict | None:
    """The holes along the bar ``facts`` describes, as placements -- or ``None``.

    ``{"leg", "a", "z", "diameter", "count", "chain_from"}``: ``a`` is across the leg from the start of
    its outside extent (the walk's start), ``z`` the centres along the bar. Refused: no holes, no size,
    a face that is no leg of this section, distances across it that do not add up to it, and a chain
    the count and the bar's length cannot make.
    """
    if not isinstance(data, dict) or data.get("has_holes") is not True:
        return None
    d = _positive(data.get("hole_diameter_mm"))
    face = _positive(data.get("face_width_mm"))
    try:
        count = int(data.get("hole_count"))
    except (TypeError, ValueError):
        return None
    if d is None or face is None or count < 1:
        return None
    legs = [float(v) for v in facts.get("legs") or []]
    match = [i for i, v in enumerate(legs) if abs(v - face) <= _MATCH_MM]
    if len(match) != 1 or len(legs) < 2:
        return None                                   # no leg, or two legs it could be
    leg = match[0]
    if 0 < leg < len(legs) - 1:
        return None                                   # a middle leg has two bend edges, no free one
    to_bend, to_free = _positive(data.get("to_bend_edge_mm")), _positive(data.get("to_free_edge_mm"))
    if to_bend is None and to_free is None:
        return None
    to_bend = to_bend if to_bend is not None else face - to_free
    to_free = to_free if to_free is not None else face - to_bend
    if abs(to_bend + to_free - face) > 1.0:
        return None
    # The walk starts at the FIRST leg's free end and ends at the LAST leg's free end; every other end
    # of those legs is a bend. `a` runs along the leg in walking order.
    a = to_free if leg == 0 else to_bend
    chain = [float(v) for v in data.get("positions_chain_mm") or [] if _positive(v) is not None]
    found = _hole_positions(chain, count, float(facts["length"]))
    if found is None:
        return None
    z, how = found
    return {"leg": leg, "a": round(a, 3), "z": z, "diameter": d, "count": count, "chain_from": how}


async def ask_bar_holes(png: Path, facts: dict) -> dict | None:
    """The holes along the bar ``facts`` describes, or ``None`` (none drawn, inconsistent, unreadable, down)."""
    try:
        import httpx

        from extract_sketch_qwen9b import DEFAULT_QWEN9B_MODEL, DEFAULT_QWEN9B_URL

        base = (DEFAULT_QWEN9B_URL or "").rstrip("/")
        img = _b64(png)
        if not base or img is None:
            return None
        body = {
            "model": DEFAULT_QWEN9B_MODEL,
            "temperature": 0.0,
            "max_tokens": 700,
            "messages": [{"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img}"}},
                {"type": "text", "text": _bar_holes_prompt(facts)},
            ]}],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "bar_holes", "strict": True, "schema": _BAR_HOLES_SCHEMA},
            },
        }
        headers = {}
        try:
            from factory_vlm_spark import openai_auth_headers

            headers = openai_auth_headers() or {}
        except Exception:  # noqa: BLE001
            headers = {}
        async with httpx.AsyncClient(timeout=TIMEOUT_S) as client:
            resp = await client.post(f"{base}/chat/completions", json=body, headers=headers)
        if resp.status_code >= 400:
            return None
        content = resp.json()["choices"][0]["message"].get("content") or ""
        return clean_bar_holes(json.loads(content), facts)
    except Exception:  # noqa: BLE001 -- holes nobody could read leave the bar plain
        return None


_CALLOUT_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["corner_radii_mm", "hole_diameters_mm", "dimension_numbers_mm"],
    "properties": {
        "corner_radii_mm": {"type": "array", "items": {"type": "number"}, "maxItems": 8},
        "hole_diameters_mm": {"type": "array", "items": {"type": "number"}, "maxItems": 8},
        "dimension_numbers_mm": {"type": "array", "items": {"type": "number"}, "maxItems": 40},
    },
}

_CALLOUT_PROMPT = (
    "Read the radius and hole-diameter callouts PRINTED on this engineering drawing. They are often "
    "written along slanted leader lines. Do not estimate anything from the picture; copy numbers "
    "that are written. "
    "corner_radii_mm: every callout of the form R<number> (a corner radius), in millimetres, each "
    "distinct value once. "
    "hole_diameters_mm: every callout of the form φ<number> or Ø<number> (a hole "
    "diameter), in millimetres, each distinct value once. "
    "dimension_numbers_mm: every other dimension number printed on the drawing (the numbers on "
    "dimension lines, not radii or diameters), each distinct value once. "
    "Empty lists if there are none."
)


def clean_callouts(data: object) -> dict | None:
    """The callout numbers as plain lists of positive finite numbers, or ``None`` when unusable."""
    if not isinstance(data, dict):
        return None
    out: dict[str, list[float]] = {}
    for src, dst in (("corner_radii_mm", "radii"), ("hole_diameters_mm", "diameters"),
                     ("dimension_numbers_mm", "numbers")):
        vals = data.get(src)
        if not isinstance(vals, list):
            return None
        good: list[float] = []
        for v in vals:
            try:
                f = float(v)
            except (TypeError, ValueError):
                continue
            if 0.0 < f < 1000.0 and f == f:
                good.append(round(f, 3))
        out[dst] = sorted(set(good))
    return out


async def ask_callouts(png: Path) -> dict | None:
    """The radius and diameter callouts the page prints, as PROPOSALS -- or ``None`` (down, unreadable).

    The OCR reads text laid along a slanted leader badly (a radius on a 45-degree leader can come
    back as a different number, a diameter not at all), and those are exactly where radii and hole sizes are
    stated. The model reads them; nothing here is believed until the page's own ink agrees
    (`engineering_parser.corner_radii`, `bracket_details`): a number the model misread has no arc
    or ring to land on.
    """
    try:
        import httpx

        from extract_sketch_qwen9b import DEFAULT_QWEN9B_MODEL, DEFAULT_QWEN9B_URL

        base = (DEFAULT_QWEN9B_URL or "").rstrip("/")
        img = _b64(png)
        if not base or img is None:
            return None
        body = {
            "model": DEFAULT_QWEN9B_MODEL,
            "temperature": 0.0,
            "max_tokens": 200,
            "messages": [{"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img}"}},
                {"type": "text", "text": _CALLOUT_PROMPT},
            ]}],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "callout_look", "strict": True, "schema": _CALLOUT_SCHEMA},
            },
        }
        headers = {}
        try:
            from factory_vlm_spark import openai_auth_headers

            headers = openai_auth_headers() or {}
        except Exception:  # noqa: BLE001
            headers = {}
        async with httpx.AsyncClient(timeout=TIMEOUT_S) as client:
            resp = await client.post(f"{base}/chat/completions", json=body, headers=headers)
        if resp.status_code >= 400:
            return None
        content = resp.json()["choices"][0]["message"].get("content") or ""
        return clean_callouts(json.loads(content))
    except Exception:  # noqa: BLE001 -- a page nobody could look at abstains
        return None
