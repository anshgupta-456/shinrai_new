"""Ask the VLM to read the one note that states the material size.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

WHY. On these fax sheets the single most informative line is a size note — handwritten at
the foot of a CAD drawing, or a filled-in row of an order-form table — and it gives
thickness, width and length together. The OCR lane cannot read it. MEASURED 2026-09-10:

    3d_3_2  the note "9t x 100 x 360 = 2枚 黒皮" is NOT in the OCR at all, not on the full
            page (44 items) and not on a 2x crop of the strip it sits in. Meanwhile the
            thickness the harvest DOES find is 6.0, out of the noise `ヨーł6`.
    3d_4_1  the rib table's data row reads `７ｏＸＳｏゝiＳぇiぱ`. A full-resolution crop
            recovers 70, C25 and 15, and still turns 150 into "1.5" — a decimal that was
            never written, which is worse than a miss because it is plausible.

Asked the same crops as ONE bounded question, the VLM returned `9t x 100 x 360 = 2枚黒田`
and `{A:70, B:150, a:15, b:15, RC:C25, thickness_mm:t9, quantity:4}`. Every number correct.

TRUST. This reads TEXT, never coordinates: the VLM is not asked where anything is, only
what a region says, which is the same division the product already runs on — deterministic
extractors own geometry, the model reads and verifies. Values come back tagged `vlm`, rank
5, the same as an OCR callout, so nothing here outranks a positioned deterministic read.

FAIL-SAFE, and it matters more than the feature. No VLM configured, a timeout, a refusal,
an unparseable reply, or a value outside what a mill actually rolls -> ``None`` and the
job is exactly as it was. The lane can only ADD a reading where there was none.

DEFAULT OFF (``FACTORY_NOTE_REREAD=1``). It costs one vision round trip per page and has
not been measured across the corpus.
"""
from __future__ import annotations

import base64
import json
import os
import re
from pathlib import Path
from typing import Any, Callable

#: A thickness this lane will accept. Wider than the JIS table on purpose — the caller
#: decides whether to snap; this only refuses the absurd, which is what a hallucination
#: looks like when it comes.
MIN_T_MM = 0.2
MAX_T_MM = 60.0
#: An outline dimension. A sheet is not 4 metres and not 3 millimetres.
MIN_SPAN_MM = 5.0
MAX_SPAN_MM = 4000.0

_NUM = re.compile(r"(\d+(?:\.\d+)?)")
#: "9t", "t9", "9 t" — the thickness half of a size note, either order.
_T_FORMS = (
    re.compile(r"(?<![\d.])(\d+(?:\.\d+)?)\s*[tT](?![A-Za-z])"),
    re.compile(r"(?<![A-Za-z])[tT]\s*(\d+(?:\.\d+)?)"),
)


def note_reread_enabled() -> bool:
    from factory_kernel.switches import switch_on

    return switch_on("FACTORY_NOTE_REREAD", default=False)


#: The question. One region, one answer, an explicit way to say no.
#: MEASURED 2026-11-26 on 013-260303-4586-HT (two parts, handwritten `SUS304 (2B) 6ᵗ-1` and `4ᵗ-1`, the t small and
#: raised): asked only about size notes like '9t x 100 x 360', the model found no note on part 1 and read part 2 as
#: 10 mm, 270 wide; told that a material note carries the thickness with a raised t and a quantity after it, it read
#: 6 and 4 (and 150 x 90, 170 x 125) twice each, and still 9 / 9 on the 3d_3_2 and 3d_4_1 notes this was made for.
PROMPT = (
    "This is part of a Japanese engineering drawing or steel order form. Somewhere in it a note states the "
    "MATERIAL and its THICKNESS, often with the quantity: for example '9t x 100 x 360', a row under a header like "
    "'A x B x a x b ... 板厚 数量', 'SS400 t3.2', or 'SUS304 (2B) 6t-1' where 6t means 6 mm thick and -1 means one "
    "piece. In handwriting the t is often written small and raised after the number, like a superscript.\n"
    "Reply with ONLY a JSON object: "
    '{"thickness_mm": <number or null>, "span_a_mm": <number or null>, '
    '"span_b_mm": <number or null>}\n'
    "thickness_mm is the number the t belongs to -- never a dimension drawn on the part, never the quantity. "
    "Use only digits that are actually written. Do not infer, do not convert, do not "
    "guess a decimal point. If you cannot read the note, reply {} and nothing else."
)


def _plausible(value: Any, lo: float, hi: float) -> float | None:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    return v if lo <= v <= hi else None


def parse_note_reply(text: str) -> dict[str, float] | None:
    """The model's reply as validated millimetres, or ``None``.

    Tolerates a fenced block and surrounding chatter, because a vision model wraps JSON
    in ``` about half the time and refusing that would throw away a correct read.
    """
    if not text:
        return None
    blob = text.strip()
    fence = re.search(r"\{.*\}", blob, re.S)
    if not fence:
        return None
    try:
        raw = json.loads(fence.group(0))
    except Exception:  # noqa: BLE001 — an unparseable reply is a no-answer, not a failure
        return None
    if not isinstance(raw, dict):
        return None

    out: dict[str, float] = {}
    t = raw.get("thickness_mm")
    if isinstance(t, str):
        for pat in _T_FORMS:
            m = pat.search(t)
            if m:
                t = m.group(1)
                break
        else:
            m = _NUM.search(t)
            t = m.group(1) if m else None
    t = _plausible(t, MIN_T_MM, MAX_T_MM)
    if t is not None:
        out["thickness_mm"] = t

    spans = []
    for key in ("span_a_mm", "span_b_mm"):
        v = raw.get(key)
        if isinstance(v, str):
            m = _NUM.search(v)
            v = m.group(1) if m else None
        v = _plausible(v, MIN_SPAN_MM, MAX_SPAN_MM)
        if v is not None:
            spans.append(v)
    if len(spans) == 2:
        out["span_a_mm"], out["span_b_mm"] = max(spans), min(spans)

    return out or None


def read_size_note(
    image_path: Path | str,
    *,
    ask: Callable[[str, bytes], str] | None = None,
) -> dict[str, float] | None:
    """The size note this page states, or ``None``. Never raises.

    ``ask`` takes ``(prompt, png_bytes)`` and returns the model's text; the default talks
    to the configured vision endpoint. Injected so the whole lane is testable without a
    network, which is how the prompt and the validation get covered at all.
    """
    try:
        p = Path(image_path)
        if not p.is_file():
            return None
        png = p.read_bytes()
    except Exception:  # noqa: BLE001
        return None
    try:
        reply = (ask or _ask_vlm)(PROMPT, png)
    except Exception as exc:  # noqa: BLE001 — a rescue that raises is worse than no rescue
        print(f"[factory] note re-read skipped: {type(exc).__name__}: {exc}", flush=True)
        return None
    return parse_note_reply(reply or "")


def _ask_vlm(prompt: str, png: bytes) -> str:
    """One call to the vision endpoint. Empty string when none is configured."""
    import httpx

    base = (
        os.environ.get("FACTORY_QWEN9B_VL_URL")
        or os.environ.get("SHINRAI_FACTORY_VISION_URL")
        or ""
    ).rstrip("/")
    if not base:
        return ""
    model = os.environ.get("FACTORY_QWEN9B_VL_MODEL", "qwen35-9b-vision")
    timeout = float(os.environ.get("FACTORY_NOTE_REREAD_TIMEOUT", "120"))
    b64 = base64.b64encode(png).decode()
    body = {
        "model": model,
        "temperature": 0,
        "max_tokens": 200,
        "messages": [{
            "role": "user",
            "content": [
                {"type": "text", "text": prompt},
                {"type": "image_url",
                 "image_url": {"url": "data:image/png;base64," + b64}},
            ],
        }],
    }
    with httpx.Client(timeout=timeout) as client:
        r = client.post(f"{base}/chat/completions", json=body)
        r.raise_for_status()
        return str(r.json()["choices"][0]["message"]["content"] or "")
