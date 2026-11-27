"""Merge vision SketchIR with deterministic OCR dimension readings.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Doctrine (SHINRAI TRUST): ingest/OCR owns labeled *numbers*; vision owns
topology (entities, hole placement, extrude intent). OCR wins on numeric
conflicts when the label is explicit (φ, R, t=, mm, in).
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Any

from factory_kernel.ir import ClarifyItem, parse_sketch_ir
from factory_kernel.stock_gauge import is_stock
from factory_kernel.ocr_alphabet import PHI_BARE

# JA + EN dimension label patterns (hand-drawn sketches)
# JA OCR often reads handwritten φ as の (hiragana no). Do NOT bare-match
# leading "O/0 + digits" — that harvested part-number noise (AO770-08 → ø8).
# A capital O is the commonest OCR misread of φ on a hole callout. Matched
# CASE-SENSITIVELY with (?-i:O), and only when no letter precedes it: this pattern is
# IGNORECASE as a whole, so a bare o would turn every "No. 1393" and "No. 5334" in these
# fax headers into a hole. Both strings appear in this corpus.
# A dollar sign is the other common OCR misread of φ on these faxes: normaldrawing_1
# prints its hole callouts as "$13" and "$3" for what the sheet says are 4-φ13 and
# 2-φ10. Guarded against a preceding letter or digit so it cannot eat a price or a
# trailing figure; these are JP sheets, where money is written in yen, not dollars.
_RE_DIAMETER = re.compile(
    r"(?:直径|DIA\.?|D\s*[=:]\s*|(?-i:" + PHI_BARE + r"))\s*(\d+(?:\.\d+)?)\s*(mm|in|\"|″)?",
    re.IGNORECASE,
)
_RE_RADIUS = re.compile(
    r"(?:R\s*[=:]?\s*|半径\s*)(\d+(?:\.\d+)?)\s*(mm|in|\"|″)?",
    re.IGNORECASE,
)
# Sheet gauge / thickness. Do NOT bare-match trailing "t:" inside English words
# (Height: 340 / Width: 100) - that produced 340mm "thickness" cubes on hoppers.
# [łⅠ†] are OCR misreads of a handwritten "t", and they are held to a STRICTER
# rule than a real t: they must START a token. MEASURED 2026-09-10 on 3d_3_2, where
# "ヨーł6" in the title-block noise was read as a 6mm sheet - a thickness the drawing
# never states, on a sheet whose real gauge (9t, handwritten) the OCR cannot see at all.
# A false gauge is worse than none: it satisfies every "did we read a thickness" check
# and blocks the lanes that exist to fill that hole.
# A `t` GLUED TO THE END OF A NUMBER is that number's suffix (`9t`, `3.2t`), so it prefixes the next number only when
# nothing separates them (`SS400t3.2`). MEASURED 2026-11-26 on KS-452 page 1: the chain `74 80 80 74` came back from
# the OCR as `n4 80 8t 14`, and `t 14` was harvested as a 14 mm gauge on a sheet that says t3.2.
_RE_THICKNESS = re.compile(
    r"(?:(?<![A-Za-z0-9.])[tT]\s*[=:＝]?\s*|(?<=[0-9.])[tT][=:＝]?(?=\d)"
    r"|(?<![^\s(\[])[łⅠ†]\s*[=:＝]?\s*|厚\s*[=:＝]?\s*|板厚\s*[=:＝]?\s*)"
    r"(\d+(?:\.\d+)?)\s*(mm|in|\"|″)?",
    re.IGNORECASE,
)
# Title-block material gauges: "SPHC 3.2t", "SUS304 1.6ｔ", "材質: SPCC 2.3t"
# Number must sit immediately before t (optional thin space only — never cross newlines,
# or "SUS304 No.1\nt8" becomes thickness=1).
_RE_MATERIAL_GAUGE = re.compile(
    r"(?:SPHC|SPCC|SECC|SGCC|SPH[A-Z]?|SS\d{3,4}|SUS\d{3}|SCM\d{3}|A\d{4})"
    r"[^\n\d]{0,16}?(\d+(?:\.\d+)?)[^\S\n]{0,2}[tｔT](?![A-Za-z])",
    re.IGNORECASE,
)
#: The thickness written as a LABELLED value: `Thickness: 2 mm`, a markdown table row
#: `| **Thickness** | 2 mm |`, `厚さ: 2`. A label says WHICH dimension a number is,
#: which is the same standing the `t=` prefix has and stronger than a bare number --
#: the rule `labelled_overall` and the slot-callout reader already follow.
#:
#: MEASURED 2026-09-13 on 596-260702-3147-BIN, a brass strip: the sheet says `真鍮
#: t2mm`, the doc lane wrote `| **Thickness** | 2 mm |` and `thickness 2mm` in three
#: places, and every pattern here missed all of them -- `t` wants to prefix its digits
#: and the gauge patterns want a material word. With nothing read, the extrude fell to
#: an ESTIMATE of 3.2 (a stock gauge, wearing the label of a reading), a 60 % material
#: error on eight pieces.
_RE_LABELLED_THICKNESS = re.compile(
    r"(?:thickness|板\s*厚|厚\s*さ)\W{0,8}(\d+(?:\.\d+)?)\s*(?:mm)?",
    re.IGNORECASE,
)
# Standalone "3.2t" / "2.3ｔ" near 材質 / material (not years / outline dims)
_RE_BARE_GAUGE_T = re.compile(
    r"(?:材質|材料|MAT(?:ERIAL)?\.?|板厚|厚さ)[^\n]{0,40}?"
    r"(?<![\d.])(\d+(?:\.\d+)?)[^\S\n]{0,2}[tｔT](?![A-Za-z])",
    re.IGNORECASE,
)
# A BARE "3.2t" with no material word anywhere near it. Deliberately has no context
# requirement, and is therefore only ever accepted when the value IS a stock gauge --
# see the last-resort block in `best_sheet_thickness` for why that substitutes for one.
_RE_ANY_GAUGE_T = re.compile(
    r"(?<![\d.])(\d+(?:\.\d+)?)[^\S\n]{0,2}[tｔT](?![A-Za-z])",
)
# THE GRADE'S OWN NUMBER. `SS16`, `SPCC 3.2`, `SUS 2.0`: a steel prefix glued to a one-
# or two-digit number is a shop's shorthand for the gauge -- JIS grade numbers are three
# or four digits (SS400, SUS304, SPH270), so a shorter number after the prefix is not a
# grade. MEASURED 2026-09-11 on a customer sheet: the sheet says `SS16 t ＝2枚`, one lane delivered
# it as `SS16 + =2枚` (the t read as a plus) and the other as `SS16 (Steel)`, and every
# reader above lost the 16 -- so the vision model's 5, a slot's elongation dimension,
# stood as the thickness of a 16 mm strip. Refused when a letter follows the number
# (`2B` is a finish; `mm` is allowed) or a count unit does (`SPCC 2枚` is two sheets);
# accepted only when the number is a stock gauge (`SS41`, an old grade, is not).
_RE_GRADE_GAUGE_SHORTHAND = re.compile(
    r"(?<![A-Za-z0-9])(?:SS|SUS|SPHC|SPCC|SECC|SGCC|SPH|SPC|SCM|FCD|FC)"
    r"[ \u3000]?(\d{1,2}(?:\.\d+)?)"
    r"(?![\d.])(?!(?!mm\b)[A-Za-z])(?!\s*(?:枚|個|台|本|pcs?\b|pieces?\b|sets?\b))",
)
# Plausible sheet / plate stock thickness (mm). Outline dims (340) and years (2026) are not t.
_MIN_SHEET_THICKNESS_MM = 0.2
_MAX_SHEET_THICKNESS_MM = 50.0
_PREFERRED_SHEET_THICKNESS_MM = 25.0
_RE_LINEAR = re.compile(
    r"(?<![\d.])(\d+(?:\.\d+)?)\s*(mm|in|\"|″)(?![\d.])",
    re.IGNORECASE,
)
_RE_WXH_PLATE = re.compile(
    r"(?<![\d.])(\d+(?:\.\d+)?)\s*[xX×]\s*(\d+(?:\.\d+)?)(?:\s*(?:mm|in|\"|″))?",
    re.IGNORECASE,
)
_RE_BARE_NUMBER = re.compile(r"(?<![\d.])(\d+(?:\.\d+)?)(?![\d.])")
#: A bare, unlabelled number below this is not a part dimension — it is a quantity, an
#: item index or a note number. Measured: a bare `1` bound as an extent on
#: normaldrawing_2. The smallest true extent across the five customer pairs is 80 mm.
MIN_BARE_LINEAR_MM = 3.0

# Commercial / administrative tokens that carry digits but are NEVER geometry. On the
# 2026-07-02 fax (3d_1) `@9,710 x 1` is a yen unit price × quantity; the comma
# normaliser made it `9.710 x 1`, the W×H regex read a 9.71 × 1 plate, and because that
# made the list non-empty the real 1830 / 500 outline numbers were never harvested —
# ocr_w=9.71, holes at x=1605 → holes_off_plate. Strip these BEFORE any number is read.
_RE_COMMERCIAL = re.compile(
    r"[@＠]\s*[\d,.]+(?:\s*[xX×]\s*\d+)?"                       # @9,710 x 1 (price × qty)
    # A THOUSANDS-GROUPED amount followed by × count, with no unit, is a price times a
    # quantity whatever the prefix became: MEASURED 2026-09-11 on KS-225, `@11,000 x4`
    # arrived as `ć11,000 ×4` -- the yen/at sign OCR'd as a letter -- so the prefix rules
    # above never saw it, the comma normaliser made it `11000 ×4`, and the W×H reader
    # sized the part at 11 000 x 4 mm. Nobody dimensions a plate with a thousands comma.
    r"|(?<![\d.])\d{1,3}(?:,\d{3})+\s*[xX×]\s*\d+(?![\d.]*\s*(?:mm|in|\"|″))"
    r"|[¥￥]\s*[\d,.]+"                                          # ¥12,000
    r"|(?<![A-Za-z])NO\.?\s*[\d\-]+"                             # NO. 5735 / No.1332-0011
    r"|(?<![A-Za-z])P\.?\s*\d+\s*/\s*\d+"                        # P. 1/2 · P.001/001 (fax page)
    r"|[xX×]\s*\d+\s*(?:枚|個|台|本|pcs?|sets?)(?![A-Za-z])"       # ×20 枚 (quantity)
    # A NUMBER WITH A COUNT UNIT IS A QUANTITY, whatever precedes it. `SS16 t ＝2枚` is
    # "SS400, 16 mm, = 2 sheets": the thickness is the 16 and the 2 is how many. The
    # `t =` reader took the 2 (MEASURED 2026-09-11, a customer sheet) because only the `×N 枚`
    # spelling was stripped. The unit marks the count; the sign before it does not
    # matter.
    r"|(?:[=＝:：]\s*)?\d+(?:\.\d+)?\s*(?:枚|個|台|本|pcs?|pieces?|sets?)(?![A-Za-z])"
    # A MATERIAL GRADE is digits that are not a dimension. Measured 2026-09-07: on
    # easy_drawing_1 both sheets say `SUS304`, so `304` was each page's largest number and
    # the two pages "agreed" on a 304 mm part — which made a six-part quotation look like
    # one part drawn twice. The grade must go before any number is read, on every lane.
    r"|(?<![A-Za-z])(?:SUS|SS|SPHC|SPCC|SECC|SGCC|SPH|SPC|SCM|SKD|SK|FC|FCD)\s?\d{2,4}"
    r"(?![\d.])"
    # Aluminium grades are FOUR digits and never spaced: A5052, A6063. `A\d{2,4}\s?` also
    # ate the `A 100` of `25A 100-200`, where 25A is a pipe size and 100 a dimension.
    r"|(?<![A-Za-z])A\d{4}(?![\d.])"
    r"|(?<![A-Za-z])S\d{2}C(?![A-Za-z])"                         # S45C carbon steel
    # LETTERHEAD. Measured 2026-09-07: easy_drawing_1's two sheets share a footer reading
    # `TEL 048-282-4728 / FAX 048-282-4729` and a `2026年2月28日` date, so 4729 and 2026
    # were the largest numbers on BOTH pages — the two sheets "agreed" on a 4729 mm part
    # and a six-part quotation never split. A phone number is not a dimension on any lane.
    r"|(?:TEL|FAX|PHONE|℡|電話)[.:：]?\s*[\d\-()（）\s]{7,}"
    r"|(?<![\d.])\d{2,4}-\d{2,4}-\d{3,4}(?![\d.])"                  # 048-282-4728
    r"|(?<![\d.])(?:19|20)\d{2}\s*[年/.\-](?![\d.]{0,2}mm)"      # 2026年 / 2026/
    r"|令和\s*\d+\s*年",                             # 令和8年
    re.IGNORECASE,
)
# Thousands separator vs decimal comma, decided by digit count: `1,830` is a JA/EN
# thousands group (three digits) and joins; `12,9` is a European decimal and splits.
_RE_THOUSANDS_COMMA = re.compile(r"(?<=\d),(?=\d{3}(?!\d))")
_RE_DECIMAL_COMMA = re.compile(r"(?<=\d),(?=\d{1,2}(?!\d))")


#: The largest outline any lane may read, in mm. Mirrors the bound `labelled_overall`
#: applies (5 <= v <= 20000): larger than a sheet of stock is not a part.
PLAUSIBLE_OUTLINE_MAX_MM = 20000.0


def strip_commercial_tokens(text: str) -> str:
    """Remove prices, yen amounts, form/fax numbers and quantity suffixes."""
    return _RE_COMMERCIAL.sub(" ", text or "")


def normalize_numeric_commas(text: str) -> str:
    """`1,830` → `1830`; `12,9` → `12.9`. Thousands first, so a group never splits."""
    text = _RE_THOUSANDS_COMMA.sub("", text or "")
    return _RE_DECIMAL_COMMA.sub(".", text)


_BUSINESS_FORM_RE = re.compile(
    r"見積|回答|注文|発注|連絡書|株式会社|有限会社|TEL|FAX|E-?mail|No\.?|依頼|納期|御中",
    re.IGNORECASE,
)

# Manufacturing metadata read from OCR/title-block text — advisory (populates the
# typed manufacturing block + carried semantic dimensions), never geometry.
_RE_THREAD = re.compile(r"(?<![A-Za-z0-9])M(\d{1,3})(?:\s*[×xX]\s*(\d+(?:\.\d+)?))?(?![A-Za-z0-9])")
_RE_ANGLE = re.compile(r"(\d+(?:\.\d+)?)\s*[°˚]")
_RE_FINISH = re.compile(r"\b(?:Ra|Rz|Ry)\s*\d+(?:\.\d+)?", re.IGNORECASE)
_RE_HEAT = re.compile(r"(?:HRC\s*\d+(?:\s*[-〜~]\s*\d+)?|熱処理[^\n]{0,20}|焼入れ|焼鈍|浸炭|窒化)")


def parse_ocr_manufacturing(text: str) -> dict[str, Any]:
    """Read thread specs, angles, surface finish and heat treatment from OCR text.

    All advisory: threads/finish/heat land in the manufacturing block; angles
    become carried semantic dimensions. Nothing here fabricates geometry.
    """
    blob = normalize_numeric_commas(strip_commercial_tokens(text))
    threads: list[str] = []
    for m in _RE_THREAD.finditer(blob):
        spec = f"M{m.group(1)}" + (f"x{m.group(2)}" if m.group(2) else "")
        if spec not in threads:
            threads.append(spec)
    angles: list[float] = []
    for m in _RE_ANGLE.finditer(blob):
        try:
            v = float(m.group(1))
        except ValueError:
            continue
        if 0 < v < 360 and v not in angles:
            angles.append(v)
    finish_m = _RE_FINISH.search(blob)
    heat_m = _RE_HEAT.search(blob)
    return {
        "thread_specs": threads,
        "angles": angles,
        "surface_finish": finish_m.group(0).replace(" ", "") if finish_m else None,
        "heat_treatment": heat_m.group(0).strip() if heat_m else None,
    }


@dataclass
class OcrDimension:
    kind: str  # diameter | radius | linear | thickness
    value: float
    unit: str | None
    source: str


def _norm_unit(raw: str | None) -> str | None:
    if not raw:
        return None
    r = raw.lower().strip()
    if r in {"mm", "millimeter", "millimeters"}:
        return "mm"
    if r in {"in", '"', "″", "inch", "inches"}:
        return "in"
    return None


def _is_plausible_sheet_thickness(value: float, *, unit: str | None = None) -> bool:
    """Reject outline heights / years misread as t=."""
    v = float(value)
    if unit == "in":
        # Convert-ish gate: 0.008–2 in ≈ 0.2–50 mm
        return 0.008 <= v <= 2.0
    return _MIN_SHEET_THICKNESS_MM <= v <= _MAX_SHEET_THICKNESS_MM


#: Words that tie a stated radius to the OUTLINE'S CORNERS rather than to a fillet on
#: some feature. `4-R5` says it by counting instead, which is why the count is a second
#: way in below.
_RE_CORNER_WORD = re.compile(
    r"corner|角部|角R|かどR|四隅|all\s+four|4\s*[-x×]\s*R", re.IGNORECASE
)


def corner_radius_mm(text: str, short_side_mm: float) -> float | None:
    """The radius the sheet states for the outline's corners, or ``None``.

    A drawing carries radii for several reasons -- a fillet under a boss, a relief, the
    corners of the blank -- and only the last belongs on the profile. Two things have to
    hold: the number must be sayable as a corner of THIS part (a radius at or above a
    quarter of the short side is not a corner, it is the shape), and the text must tie it
    to the corners, either in words or by counting four of them.

    MEASURED 2026-09-12 on the a flange, whose sheet says
    `**Corner Radius:** R5 (all four corners)`. Nothing read it, so a part drawn with
    rounded corners was rebuilt square and shipped that way.
    """
    blob = strip_markup(text or "")
    if not _RE_CORNER_WORD.search(blob):
        return None
    limit = float(short_side_mm) / 4.0 if short_side_mm and short_side_mm > 0 else None
    radii = [
        d.value for d in parse_ocr_dimensions(blob)
        if d.kind == "radius" and d.value > 0 and (limit is None or d.value <= limit)
    ]
    return min(radii) if radii else None


def harvest_sheet_thickness(text: str) -> float | None:
    """Best sheet-gauge reading from title block / OCR (SPHC 3.2t, t=3, 板厚)."""
    dims = parse_ocr_dimensions(text or "")
    return best_sheet_thickness(dims, text or "")


def _ocr_blob(data: dict[str, Any], ocr_text: str = "") -> str:
    blob = ocr_text or ""
    meta = data.get("metadata") if isinstance(data.get("metadata"), dict) else {}
    if not blob and isinstance(meta, dict):
        blob = str(meta.get("ocr_text") or "")
    return blob


#: How much of the text rides on `metadata.ocr_text`, for the prompts and records that
#: read it. The full text a job was verified against rides beside it.
OCR_TEXT_CAP = 4000


def stamp_ocr_text(meta: dict[str, Any], text: str) -> None:
    """Record the text this IR was read and verified against.

    `metadata.ocr_text` is capped, and the API's commit-point verify -- the only report
    readiness consults -- read it back truncated, while the pipeline had verified on the
    whole text. The doc-lane markdown goes in at chunk 0 and runs to tens of thousands of
    characters, so on those jobs every OCR callout and sheet note past character 4000
    stopped being able to raise anything at the final check: a `6-φ13` in a later chunk
    no longer produced `feature_count_underfit` (audit 2026-09-24, A5). The full text is
    kept as `ocr_text_full` whenever it is longer than the cap.
    """
    text = str(text or "")
    meta["ocr_text"] = text[:OCR_TEXT_CAP]
    if len(text) > OCR_TEXT_CAP:
        meta["ocr_text_full"] = text
    else:
        meta.pop("ocr_text_full", None)


#: Dimension sources that are a PROPOSAL, not a reading. Unstamped (legacy) dimensions
#: are not in this set: the vision normalizer stamps every model dimension `vlm`.
_PROPOSED_THICKNESS_SOURCES = frozenset({"vlm", "constraint_graph", "extent_guess", "cv"})


def resolve_authoritative_thickness(
    data: dict[str, Any], ocr_text: str = "", *, trusted_only: bool = False
) -> float | None:
    """The sheet thickness backed by EVIDENCE: an OCR gauge callout, or an explicit
    t=/thickness dimension already carried on the IR. Returns None when neither exists.

    Single source of truth for the three call-sites that ask "what thickness did the
    drawing actually state" — ``sanitize_plate_extrude`` (clamp an existing extrude to
    it), ``ensure_plate_extrude`` (synthesise one from it), and the fabrication guard
    (a None here means an existing extrude height was never read, only invented).

    ``trusted_only`` skips dimensions whose ``source`` is a proposal (the vision model,
    a guess). The fabrication guard needs it: without it the model's own ``plate.t``
    vouched for the model's own extrude, so ``synthetic_dimension`` could never fire on
    exactly the case it exists for (audit 2026-09-24, C1).
    """
    blob = _ocr_blob(data, ocr_text)
    sheet_t = harvest_sheet_thickness(blob)
    if sheet_t is not None:
        return sheet_t
    for dim in data.get("dimensions") or []:
        if not isinstance(dim, dict):
            continue
        tid = str(dim.get("id") or "").lower()
        target = str(dim.get("target") or "").lower()
        if tid in {"ocr_thickness", "thickness", "t"} or target in {"thickness", "t"} or target.endswith(".t"):
            if trusted_only and str(dim.get("source") or "") in _PROPOSED_THICKNESS_SOURCES:
                continue
            try:
                val = float(dim.get("value"))
            except (TypeError, ValueError):
                continue
            if _is_plausible_sheet_thickness(val):
                return val
    return None


_MATERIAL_GAUGE_TOKENS = ("sphc", "spcc", "secc", "sgcc", "sus", "ss4", "材質", "板厚", "厚さ")


def sheet_thickness_candidates(ocr_dims: list[OcrDimension]) -> dict[str, list[float]]:
    """Every plausible sheet thickness on the page, by how it was labelled."""
    tiers: dict[str, list[float]] = {"material": [], "bare": [], "fallback": []}
    for d in ocr_dims:
        if d.kind != "thickness":
            continue
        if not _is_plausible_sheet_thickness(d.value, unit=d.unit):
            continue
        src = (d.source or "").lower()
        if any(tok in src for tok in _MATERIAL_GAUGE_TOKENS):
            tiers["material"].append(d.value)
        elif d.value <= _PREFERRED_SHEET_THICKNESS_MM:
            tiers["bare"].append(d.value)
        else:
            tiers["fallback"].append(d.value)
    return tiers


def best_sheet_thickness(ocr_dims: list[OcrDimension], ocr_text: str = "") -> float | None:
    """Prefer material-gauge callouts, then small plausible t= values."""
    tiers = sheet_thickness_candidates(ocr_dims)
    # IN TIERS, AS THE DOCSTRING ALWAYS SAID. Both branches used to append to one list and
    # `min()` won, so a title block's `SPHC 3.2t` had no priority over a bare `肉厚 2.0`
    # anywhere on the sheet, and the part was quoted at 2.0 for a 3.2 sheet (audit
    # 2026-09-24, C3). A material-labelled gauge now wins; the bare tier is next.
    for tier in ("material", "bare", "fallback"):
        if tiers[tier]:
            return min(tiers[tier])
    # Last resort: scan text for gauge even if parse missed (comma decimals already normalized upstream).
    blob = re.sub(r"(\d),(\d)", r"\1.\2", ocr_text or "")
    for pat in (_RE_LABELLED_THICKNESS, _RE_MATERIAL_GAUGE, _RE_BARE_GAUGE_T):
        m = pat.search(blob)
        if m:
            try:
                val = float(m.group(1))
            except ValueError:
                continue
            if _is_plausible_sheet_thickness(val):
                return val
    # The title block did not survive. `_RE_BARE_GAUGE_T` wants 材質/材料/板厚 within 40
    # characters, which is the right guard while that word is on the page: a bare number
    # before a `t` is otherwise a year or an outline dim.
    #
    # MEASURED 2026-09-09, normaldrawing_1. OCR returned the gauge line as `3.2t` alone
    # and lost 材料 entirely — no line in that whole read contains 材質, 材料, 板厚 or 厚.
    # So nothing matched, no thickness was read, and a PROPOSED 11.0 snapped to a stock
    # 10.0 and shipped labelled `thickness_source=sheet_gauge`: a number the drawing never
    # contained, wearing the label of one that was read. The sheet says 3.2t.
    #
    # So drop the proximity requirement and demand the value BE stock instead. It is the
    # same fact `stock_gauge` is built on — a mill rolls a fixed list and nothing between
    # — used as evidence rather than as a correction. It refuses exactly what the
    # proximity guard was protecting against: 2026 and 1150 are not gauges. Anything the
    # patterns above can reach has already returned, so this only ever sees text they missed.
    #
    # Full-width digits are folded first, and that is load-bearing rather than tidy:
    # Python's `\d` matches `３` but the pattern's `\.` does not match `．`, so
    # `３．２ｔ` matched only the `２` before the `ｔ` and read as 2.0 -- a stock gauge, so it
    # would have been ACCEPTED. A plausible wrong thickness is worse than none. Folded
    # only here, so the patterns above keep the behaviour they were measured with.
    fw = blob.translate(str.maketrans("０１２３４５６７８９．", "0123456789."))
    # The grade's own number, before the bare `Nt` scan: on a customer sheet the only `t` the
    # readers could see was a stray one, and the 16 sat glued to the `SS`.
    for m in _RE_GRADE_GAUGE_SHORTHAND.finditer(fw):
        val = _as_float(m.group(1))
        if val is not None and is_stock(val) and _is_plausible_sheet_thickness(val):
            return val
    stock_hits = [
        val
        for m in _RE_ANY_GAUGE_T.finditer(fw)
        for val in (_as_float(m.group(1)),)
        if val is not None and is_stock(val) and not _in_a_row_of_numbers(fw, m.start(), m.end())
        and not _beside_a_callout(fw, m.end())
    ]
    if stock_hits:
        # `min`, matching the preference the reads above already use: on a sheet carrying
        # more than one gauge the thinner is the safer quote, and the operator sees the
        # clarify either way.
        return min(stock_hits)
    return None


_RE_LONE_NUMBER = re.compile(r"(?<![\w.])\d+(?:\.\d+)?(?![\w.])")
#: A feature callout -- a letter (or φ / Ø) glued to its number: `R5`, `C5`, `M8`, `φ8`. Not `x`: `3.2t x1219`
#: is a size.
_RE_CALLOUT_NEXT = re.compile(r"[^\S\n]*[A-WYZa-wyzφΦØø⌀]-?\d")


def _beside_a_callout(text: str, end: int) -> bool:
    """Whether the `Nt` ending at ``text[end]`` runs straight into a feature callout on its line.

    MEASURED 2026-11-26 on normaldrawing_2 ③ (a photographed hand sketch): the leader arrow and the `R5` drawn at a
    corner came back from the OCR as `1t p5`, and the bare `1t` -- no material word, not in a row of numbers -- was
    taken as a 1 mm stock gauge for a plate whose own note says t3.2. A gauge written alone is followed by nothing, a
    size (`3.2t x 1219`) or words; not by a radius or a thread callout.
    """
    return bool(_RE_CALLOUT_NEXT.match(text, end))


def _in_a_row_of_numbers(text: str, start: int, end: int) -> bool:
    """Whether the `Nt` at ``text[start:end]`` is one number of a row of them on its line -- a dimension chain.

    MEASURED 2026-11-26 on KS-452 page 1: the chain `74 80 80 74` came back as `n4 80 8t 14`, and `8t` -- a garbled
    80 -- was taken as an 8 mm stock gauge on a sheet that says t3.2. A gauge with no material word near it is
    written ALONE (normaldrawing_1's `3.2t`), never between two other numbers.

    The same OCR also lists that chain one number per line (`n4 80` / `8t` / `14` / `25`), so a token alone on its line
    is in a column of numbers when the lines just above and below it hold nothing but bare numbers.
    """
    line_start = text.rfind("\n", 0, start) + 1
    line_end = text.find("\n", end)
    line = text[line_start:start] + " " + text[end:line_end if line_end >= 0 else len(text)]
    if len(_RE_LONE_NUMBER.findall(line)) >= 2:
        return True
    if line.strip():
        return False                                    # other words share its line: not a column of numbers
    prev_end = line_start - 1
    before = text[text.rfind("\n", 0, max(0, prev_end)) + 1:max(0, prev_end)] if prev_end > 0 else ""
    after_start = line_end + 1 if line_end >= 0 else len(text)
    after_end = text.find("\n", after_start)
    after = text[after_start:after_end if after_end >= 0 else len(text)]

    def _only_numbers(s: str) -> bool:
        words = s.split()
        return bool(words) and all(_RE_LONE_NUMBER.fullmatch(w) for w in words)

    def _has_number(s: str) -> bool:
        return bool(_RE_LONE_NUMBER.search(s))

    # one neighbour all numbers, the other at least carrying one (the OCR garbles some: `n4` is a 74)
    return (_only_numbers(before) and _has_number(after)) or (_has_number(before) and _only_numbers(after))


def _as_float(raw: str) -> float | None:
    try:
        return float(raw)
    except (TypeError, ValueError):
        return None


# HTML tag, e.g. `<td rowspan="3">`. A letter must follow `<` so a tolerance
# callout like `<0.05` is never mistaken for markup.
_HTML_TAG = re.compile(r"</?[A-Za-z][^>]*>")


#: LaTeX the doc lane writes for symbols every parser here reads in plain text.
_LATEX_SYMBOLS = (
    (re.compile(r"\$?\s*\\(?:phi|Phi|varphi|varnothing|emptyset|diameter|O)(?![A-Za-z])\s*\$?"), "φ"),
    (re.compile(r"\$?\s*\\times(?![A-Za-z])\s*\$?"), "×"),
    (re.compile(r"\$?\s*\\pm(?![A-Za-z])\s*\$?"), "±"),
    (re.compile(r"⌀"), "φ"),
)


def normalize_symbols(text: str) -> str:
    """The doc lane's LaTeX symbols as the plain characters the parsers read.

    MEASURED 2026-09-24 on 7a customer sheet: the doc lane wrote the sheet's only hole
    size as `3-$\\phi$24.5` and `**Diameter:** $\\phi$24.5`, the OCR had dropped the
    symbol (`3-24.5`), and every φ reader saw nothing -- so three ink-measured holes of
    Ø23.26 / 23.26 / 25.51 shipped `quote_ready` against a stated 24.5.
    """
    out = text or ""
    if "\\" in out or "⌀" in out:
        for pattern, plain in _LATEX_SYMBOLS:
            out = pattern.sub(plain, out)
    return out


def strip_markup(text: str) -> str:
    """Drop HTML tags, keep their text.

    The document lanes return tables as HTML. Inside a tag, `rowspan="3"` reads
    as `3"` — three inches — which silently flips a millimetre drawing to
    imperial. Attributes are layout, never dimensions; cell text is both.
    """
    return _HTML_TAG.sub(" ", normalize_symbols(text or ""))


def parse_ocr_dimensions(text: str) -> list[OcrDimension]:
    """Extract labeled dimensions from ingest OCR text."""
    plain = strip_markup(text)
    # Prices / form numbers out first, then commas: thousands join, decimals split.
    normalized = normalize_numeric_commas(strip_commercial_tokens(plain))
    dims: list[OcrDimension] = []
    seen: set[tuple[str, float]] = set()
    #: Character spans a LABELLED pattern already claimed. The bare sweep below must not
    #: re-read them: `120 x 80 t=10` was gaining a fourth "linear" 10 from the thickness
    #: it had just parsed, which is one number counted twice, not two numbers.
    consumed: list[tuple[int, int]] = []

    def add(kind: str, value: float, unit: str | None, source: str) -> None:
        key = (kind, round(value, 4))
        if key in seen:
            return
        seen.add(key)
        dims.append(OcrDimension(kind=kind, value=value, unit=unit, source=source))

    def add_thickness(value: float, unit: str | None, source: str) -> None:
        if not _is_plausible_sheet_thickness(value, unit=unit):
            return
        add("thickness", value, unit, source)

    for m in _RE_DIAMETER.finditer(normalized):
        consumed.append((m.start(), m.end()))
        add("diameter", float(m.group(1)), _norm_unit(m.group(2)), m.group(0))
    for m in _RE_RADIUS.finditer(normalized):
        consumed.append((m.start(), m.end()))
        add("radius", float(m.group(1)), _norm_unit(m.group(2)), m.group(0))
    for m in _RE_THICKNESS.finditer(normalized):
        consumed.append((m.start(), m.end()))
        add_thickness(float(m.group(1)), _norm_unit(m.group(2)), m.group(0))
    for m in _RE_MATERIAL_GAUGE.finditer(normalized):
        consumed.append((m.start(), m.end()))
        add_thickness(float(m.group(1)), "mm", m.group(0))
    for m in _RE_BARE_GAUGE_T.finditer(normalized):
        consumed.append((m.start(), m.end()))
        add_thickness(float(m.group(1)), "mm", m.group(0))
    for m in _RE_LINEAR.finditer(normalized):
        consumed.append((m.start(), m.end()))
        add("linear", float(m.group(1)), _norm_unit(m.group(2)), m.group(0))
    # Plate W×H callouts without explicit unit (e.g. "120 x 80" or "120×80")
    for m in _RE_WXH_PLATE.finditer(normalized):
        consumed.append((m.start(), m.end()))
        add("linear", float(m.group(1)), None, m.group(0))
        add("linear", float(m.group(2)), None, m.group(0))

    # Bare numbers on dimension lines. On an engineering drawing the EXTENTS are bare
    # numbers beside a dimension line, while the labelled callouts are diameters, radii and
    # gauges — so a sheet that carries any phi or t (every real drawing) must still be able
    # to reach its own extents. This used to run only `if not dims`, and measured on
    # normaldrawing_1 (2026-09-05) that discarded 1150, 576, 551 and 475 because one
    # spurious stock callout had already matched: the lane bound 57 x 50 for an
    # 1150 x 600 part, a 95 % extent error.
    #
    # Two things make the sweep safe, and both are measured rather than assumed:
    #   * spans a labelled pattern already claimed are SKIPPED, so a thickness is not
    #     re-read as a linear (`120 x 80 t=10` stays three dimensions, not four);
    #   * a value below MIN_BARE_LINEAR_MM is not a part dimension. A bare `1` on
    #     normaldrawing_2 was bound as an extent and took that pair from 97 % to 99.5 %
    #     error; the smallest true extent in the corpus is 80 mm, and the smallest bare
    #     number that could sensibly dimension a part is a single-digit fillet or gap.
    #
    # The business-form guard stays: a quotation sheet's numbers are dates, quantities and
    # phone numbers, not geometry.
    # The form check reads the UNSTRIPPED text: `No.` is one of its signals.
    if not _BUSINESS_FORM_RE.search(plain):
        for m in _RE_BARE_NUMBER.finditer(normalized):
            if any(start < m.end() and m.start() < end for start, end in consumed):
                continue
            val = float(m.group(1))
            if MIN_BARE_LINEAR_MM <= val <= 5000:
                add("linear", val, None, m.group(0))
    return dims


def _ocr_unit_hint(dims: list[OcrDimension]) -> str | None:
    units = [d.unit for d in dims if d.unit]
    if not units:
        return None
    mm_count = sum(1 for u in units if u == "mm")
    in_count = sum(1 for u in units if u == "in")
    if mm_count >= in_count:
        return "mm"
    return "in"


_RE_TITLE_GAUGE = re.compile(r"[A-Za-z]{2,5}\s*(\d+(?:\.\d+)?)\s*[tTｔ](?![A-Za-z])")
#: A grade then a decimal (`SS4.5`), the `t` being the very character OCR garbles. Used only to
#: DETECT that a sheet states more than one gauge -- over-detecting makes the override stand down.
_RE_GRADE_DECIMAL = re.compile(r"(?<![A-Za-z])[A-Za-z]{2,5}\s*(\d+\.\d+)")


def _gauges_stated(text: str) -> set[float]:
    """Every distinct sheet gauge the text states, by each pattern this module reads gauges with."""
    blob = re.sub(r"(\d),(\d)", r"\1.\2", text or "")
    blob = blob.translate(str.maketrans("０１２３４５６７８９．", "0123456789."))
    found: set[float] = set()
    for pat in (_RE_LABELLED_THICKNESS, _RE_MATERIAL_GAUGE, _RE_BARE_GAUGE_T,
                _RE_GRADE_GAUGE_SHORTHAND, _RE_TITLE_GAUGE, _RE_GRADE_DECIMAL):
        for m in pat.finditer(blob):
            val = _as_float(m.group(1))
            if val is not None and _is_plausible_sheet_thickness(val):
                found.add(round(val, 3))
    return found


def _only_gauge_stated(text: str) -> float | None:
    """The sheet's gauge when the text states exactly ONE distinct thickness, else ``None``."""
    values = _gauges_stated(text)
    return next(iter(values)) if len(values) == 1 else None


def apply_printed_gauge(data: dict[str, Any], gauge: float) -> dict[str, Any]:
    """Build a single flat body at the sheet's PRINTED gauge when the model proposed another.

    OCR owns printed numbers. Until now an extrude was clamped only when it was absurd (a
    cube); a height the model merely GUESSED stayed. MEASURED 2026-10-21 on
    a customer sheet: the strip titled `SS4.5t` came back 9 mm thick -- the model's own
    `plate.t` -- with the printed 4.5 on the sheet. Applied only to ONE flat body (several
    bodies carry their own gauges) and never over a value an operator typed. Mutates and
    returns ``data``; a no-op when there is nothing to correct.
    """
    entities = [e for e in (data.get("entities") or []) if isinstance(e, dict)]
    ops = list(data.get("ops") or [])
    dimensions = list(data.get("dimensions") or [])
    if any(e.get("kind") == "polygon" for e in entities) or any(
        isinstance(o, dict) and o.get("kind") in ("revolve", "sheet_bend") for o in ops
    ):
        return data
    rects = [e for e in entities if e.get("kind") == "rect"]
    flat_adds = [
        o for o in ops
        if isinstance(o, dict) and o.get("kind") == "extrude"
        and str(o.get("op") or "add").lower() == "add"
    ]
    operator_t = any(
        isinstance(d, dict) and str(d.get("source") or "") == "operator"
        and (str(d.get("target") or "").lower().endswith((".t", "thickness"))
             or "thickness" in str(d.get("id") or "").lower())
        for d in dimensions
    )
    if operator_t or len(flat_adds) != 1 or len(rects) != 1 or not _is_plausible_sheet_thickness(gauge):
        return data
    try:
        built = float(flat_adds[0].get("height") or 0)
    except (TypeError, ValueError):
        return data
    if built <= 0 or abs(built - gauge) <= max(0.05, 0.02 * gauge):
        return data
    flat_adds[0]["height"] = gauge
    data["dimensions"] = [
        {**d, "value": gauge, "source": "ocr_callout"}
        if isinstance(d, dict) and str(d.get("source") or "") in _PROPOSED_THICKNESS_SOURCES
        and str(d.get("target") or "").lower().endswith(".t")
        else d
        for d in dimensions
    ]
    data["ops"] = ops
    return data


def sanitize_plate_extrude(data: dict[str, Any], *, ocr_text: str = "") -> dict[str, Any]:
    """Clamp flat-plate extrude to sheet gauge — never outline W/H (hopper→cube bug).

    Mutates ``data`` in place and returns it. Leaves L-profile / polygon / revolve alone.
    """
    entities = list(data.get("entities") or [])
    ops = list(data.get("ops") or [])
    dimensions = list(data.get("dimensions") or [])
    meta = data.get("metadata") if isinstance(data.get("metadata"), dict) else {}
    blob = ocr_text or ""
    if not blob and isinstance(meta, dict):
        blob = str(meta.get("ocr_text") or "")

    has_polygon = any(isinstance(e, dict) and e.get("kind") == "polygon" for e in entities)
    has_revolve = any(isinstance(o, dict) and o.get("kind") == "revolve" for o in ops)
    has_bend = any(isinstance(o, dict) and o.get("kind") == "sheet_bend" for o in ops)
    if has_polygon or has_revolve or has_bend:
        return data

    rects = [e for e in entities if isinstance(e, dict) and e.get("kind") == "rect"]
    if not rects:
        return data

    sheet_t = resolve_authoritative_thickness(data, blob)

    # THE SHEET'S PRINTED GAUGE OUTRANKS A GAUGE THE MODEL GUESSED (see `apply_printed_gauge`)
    # -- when the text states ONE gauge. A sheet that titles each of its parts with its own
    # (`SS4.5t`, `SS2.3t`, ...) cannot decide the gauge of whichever part is read alone:
    # MEASURED 2026-10-21, a panel re-read by itself took the first title on the sheet.
    if sheet_t is not None and _only_gauge_stated(blob) is not None:
        data = apply_printed_gauge(data, sheet_t)
        ops = list(data.get("ops") or [])
        dimensions = list(data.get("dimensions") or [])

    for op in ops:
        if not isinstance(op, dict) or op.get("kind") != "extrude":
            continue
        try:
            h = float(op.get("height") or 0)
        except (TypeError, ValueError):
            continue
        # Match against plate outline — if extrude ≈ W or H, it's the block bug.
        outline_hit = False
        for r in rects:
            try:
                w = float(r.get("width") or 0)
                rh = float(r.get("height") or 0)
            except (TypeError, ValueError):
                continue
            for edge in (w, rh):
                if edge > 0 and abs(h - edge) / max(edge, 1e-6) < 0.08:
                    outline_hit = True
                    break
            if outline_hit:
                break
        absurd = h > _MAX_SHEET_THICKNESS_MM and (sheet_t is not None or outline_hit)
        if not outline_hit and not absurd:
            # Still clamp when we have a gauge and extrude is wildly larger than gauge
            if sheet_t is not None and h > max(sheet_t * 8.0, _PREFERRED_SHEET_THICKNESS_MM):
                absurd = True
            else:
                continue
        if sheet_t is not None:
            op["height"] = sheet_t
        elif outline_hit:
            # No gauge — use a conservative default so we never emit a cube.
            op["height"] = 3.0
        if sheet_t is not None and not any(
            isinstance(d, dict) and d.get("id") == "ocr_thickness" for d in dimensions
        ):
            dimensions.append(
                {
                    "type": "linear",
                    "id": "ocr_thickness",
                    "value": float(op["height"]),
                    "target": "thickness",
                    "source": "ocr_callout",
                }
            )

    data["ops"] = ops
    data["dimensions"] = dimensions
    return data


def ensure_plate_extrude(data: dict[str, Any], *, ocr_text: str = "") -> dict[str, Any]:
    """CREATE a flat-plate extrude from the OCR sheet gauge when a rect profile has no
    solid-forming op yet. Complements ``sanitize_plate_extrude`` (which only CLAMPS an
    existing extrude). This closes the EUD-path ``primary_op`` gap: the understand-first
    model emits topology + dimensions but not always an extrude op, and merge previously
    never synthesised one from OCR thickness — so a flat plate stayed 2-D.

    TRUST-safe: the height is the OCR/harvested sheet thickness (an authoritative number),
    never fabricated. Idempotent — skips when an extrude/revolve/bend already exists (so
    the legacy one-shot path is untouched) and skips formed profiles (polygon). Missing
    thickness → NO op is invented; verify then raises the honest clarify.
    """
    entities = list(data.get("entities") or [])
    ops = list(data.get("ops") or [])
    if any(isinstance(o, dict) and o.get("kind") in ("extrude", "revolve", "sheet_bend") for o in ops):
        return data
    if any(isinstance(e, dict) and e.get("kind") == "polygon" for e in entities):
        return data
    # Never resolve a turned part into a flat plate. A shaft drawn as a side-view
    # rectangle arrives here with no op, and extruding it by the OCR sheet gauge
    # produces a plausible solid of the wrong FAMILY — every number in it real, the
    # shape entirely wrong. The op-less shaft carries a `shaft_profile` clarify from
    # the converter; that clarify is the correct outcome, not a plate.
    meta_fam = data.get("metadata") if isinstance(data.get("metadata"), dict) else {}
    # `eud_part_family` is the key the EUD converter actually writes; the other two are
    # accepted so a future producer naming it plainly is covered without a second bug.
    family = str(
        meta_fam.get("eud_part_family")
        or meta_fam.get("part_family")
        or data.get("part_family")
        or ""
    ).strip().lower()
    if "shaft" in family or "revolve" in family or "turned" in family:
        return data
    rects = [e for e in entities if isinstance(e, dict) and e.get("kind") == "rect"]
    if not rects:
        return data

    sheet_t = resolve_authoritative_thickness(data, ocr_text)
    if sheet_t is None:
        return data  # no authoritative thickness → do not fabricate; verify clarifies

    profile_id = rects[0].get("id") or "plate"
    ops.append({"kind": "extrude", "profile": profile_id, "height": float(sheet_t)})
    data["ops"] = ops
    return data


def _ocr_number_tokens(text: str) -> list[float]:
    """Every numeric token OCR actually read (the authority's raw output)."""
    out: list[float] = []
    for m in re.findall(r"\d+(?:\.\d+)?", text or ""):
        try:
            out.append(float(m))
        except ValueError:
            pass
    return [v for v in out if v > 0]


def _value_in_ocr(value: float, tokens: list[float], *, tol: float = 0.03) -> bool:
    return any(abs(value - t) <= tol * max(abs(value), abs(t), 1.0) for t in tokens)


def flag_fabricated_extrude(data: dict[str, Any], *, ocr_text: str = "") -> dict[str, Any]:
    """TRUST invariant #2: a flat-plate extrude thickness that OCR never confirmed is a
    vision READING treated as authoritative — flag it so verify raises ``synthetic_dimension``
    (a hard clarify) rather than shipping a quote-ready part with an unconfirmed thickness.

    "Confirmed" = either a harvested sheet gauge (``resolve_authoritative_thickness``) OR the
    exact height appears among the OCR number tokens (so a real ``t=15`` that OCR garbled to
    "1-15" but whose digits survived still counts as read). A height that matches NEITHER was
    supplied by the vision model alone — and per invariant #1 the VLM is never the authority
    for a number that drives CAD. This is the fabricated-``extrude=1.0`` on a 2-D drawing case
    (the only signal available at inference is that the value is nowhere in OCR); it is also
    the near-miss that would otherwise ship a 32 mm "sheet" from a misread 3.2 gauge.

    Formed/polygon/revolve solids are EXEMPT — their height comes from geometry (bracket
    width, revolve profile), not a sheet gauge — the same carve-out the sibling functions use.
    Additive + idempotent: tags ``metadata['fabricated_dimensions']``, never touches geometry.
    Gated by ``FACTORY_FABRICATION_GUARD`` (default on; "0" disables for rollback).
    """
    if os.environ.get("FACTORY_FABRICATION_GUARD", "1") != "1":
        return data
    entities = list(data.get("entities") or [])
    ops = list(data.get("ops") or [])
    if any(isinstance(e, dict) and e.get("kind") == "polygon" for e in entities):
        return data  # formed profile — extrude height is bracket width, not a gauge

    def _plate_extrude(op: dict) -> bool:
        if not isinstance(op, dict) or op.get("kind") != "extrude":
            return False
        prof = op.get("profile")
        # an extrude over a polygon profile is a formed solid, not a flat plate
        return not any(
            isinstance(e, dict) and e.get("kind") == "polygon" and e.get("id") == prof
            for e in entities
        )

    heights: list[float] = []
    for op in ops:
        if _plate_extrude(op):
            try:
                h = float(op.get("height") or 0)
            except (TypeError, ValueError):
                continue
            if h > 0:
                heights.append(h)
    if not heights:
        return data

    if resolve_authoritative_thickness(data, ocr_text, trusted_only=True) is not None:
        return data  # a real gauge backs the thickness — trusted
    tokens = _ocr_number_tokens(_ocr_blob(data, ocr_text))
    if all(_value_in_ocr(h, tokens) for h in heights):
        return data  # every height's digits are present in the OCR — a read, not an invention

    meta = data.setdefault("metadata", {})
    if isinstance(meta, dict):
        fab = list(meta.get("fabricated_dimensions") or [])
        if "thickness" not in fab:
            fab.append("thickness")
        meta["fabricated_dimensions"] = fab
    return data


def _orient_extent_pair(
    larger: float, smaller: float, rect: dict[str, Any]
) -> tuple[float, float]:
    """``(width, height)`` for the two largest OCR linears, oriented by the entity the
    vision model DREW rather than by the assumption that parts are wider than tall.

    Found by the §6 re-projection check on its first end-to-end run (STL-RESCORE
    2026-09-04): a a plate whose IR carried no dimensions came out 660 x 495 —
    same area, same two numbers, every numeric gate green, silhouette aspect 1.33 against
    a drawn 0.75. The rule here was "the larger is the width", and a plate is not.

    Three cases, in order. The OCR pair MATCHES the entity's pair (either order, 2 %):
    keep the entity's orientation — the numbers agree and the only question was which
    is which. The pair does not match but the entity is TALLER than wide: the larger
    number is the height, because whatever OCR misread, the model saw a portrait part.
    No entity size at all (a bare OCR fallback, an older job): the old rule, because there
    is nothing to orient by and landscape is the common case.
    """
    try:
        ew, eh = float(rect.get("width") or 0), float(rect.get("height") or 0)
    except (TypeError, ValueError):
        return larger, smaller
    if ew > 0 and eh > 0:
        def _close(a: float, b: float) -> bool:
            return abs(a - b) <= 0.02 * max(a, b)

        if _close(ew, larger) and _close(eh, smaller):
            return larger, smaller
        if _close(ew, smaller) and _close(eh, larger):
            return smaller, larger
        if eh > ew:
            return smaller, larger
    return larger, smaller


def _outranks_guess(dimensions: list[dict[str, Any]], target: str) -> bool:
    """Does some candidate for ``target`` already beat "the two largest linears"?

    `extent_guess` is ranked at the bottom of `resolve._EVIDENCE_RANK` on purpose. This
    asks that same table rather than keeping a second opinion about precedence here.
    """
    from .resolve import _evidence_rank, _RANK_EXTENT

    for d in dimensions:
        if not isinstance(d, dict) or str(d.get("target") or "") != target:
            continue
        if _evidence_rank(d.get("source"), str(d.get("id") or "")) > _RANK_EXTENT:
            return True
    return False


def _positive(value: Any) -> float:
    """``value`` as a positive float, or 0.0 — a size nobody read is not a reading."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return 0.0
    return v if v > 0 else 0.0


def _check_hole_sizes_against_print(
    holes: list[dict[str, Any]], ocr_text: str, merged: dict[str, Any]
) -> None:
    """Every hole's size, not just one, against the sizes the sheet states.

    The printed φ corrected ONE hole -- the smallest -- and every other hole kept the
    vision model's diameter, compared with nothing: `4-φ10 2-φ13` read as Ø12 shipped
    one Ø10 and three Ø12 (audit 2026-09-24, D4). A hole within the match band of exactly
    one stated size is snapped to it (the print owns the number); a hole matching none,
    on a sheet that states sizes, is counted in `hole_diameter_unread` for the standing
    notes. A sheet that states no size leaves every hole as it is.
    """
    from factory_kernel.feature_cap import DIAMETER_MATCH_REL, stated_hole_sizes

    try:
        stated = sorted(set(stated_hole_sizes(ocr_text or "")))
    except Exception:  # noqa: BLE001 -- a check that cannot run changes nothing
        return
    if not stated:
        return
    unread = 0
    for h in holes:
        d = _positive(h.get("diameter"))
        if not d:
            continue
        near = [s for s in stated if abs(s - d) <= DIAMETER_MATCH_REL * s]
        if len(near) == 1:
            h["diameter"] = near[0]
        elif not near:
            unread += 1
    if unread and isinstance(merged, dict):
        meta = merged.get("metadata") if isinstance(merged.get("metadata"), dict) else {}
        meta["hole_diameter_unread"] = unread
        merged["metadata"] = meta


def _apply_ocr_to_ir(
    data: dict[str, Any],
    ocr_dims: list[OcrDimension],
    *,
    ocr_text: str = "",
    extent_source: str | None = None,
) -> tuple[dict[str, Any], list[ClarifyItem]]:
    """Merge OCR readings into vision-proposed SketchIR."""
    clarify: list[ClarifyItem] = []
    merged = dict(data)
    entities = list(merged.get("entities") or [])
    features = list(merged.get("features") or [])
    dimensions = list(merged.get("dimensions") or [])
    ops = list(merged.get("ops") or [])

    unit_hint = _ocr_unit_hint(ocr_dims)
    if unit_hint and merged.get("units") not in ("mm", "in"):
        merged["units"] = unit_hint

    diameters = [d for d in ocr_dims if d.kind == "diameter"]
    linears = [d for d in ocr_dims if d.kind == "linear"]
    radii = [d for d in ocr_dims if d.kind == "radius"]
    # Prefer SPHC/Nt / small t= — never apply Height:340 as extrude.
    sheet_t = best_sheet_thickness(ocr_dims, ocr_text)

    # Rect width/height from two largest distinct linears (common plate sketches),
    # oriented by the entity the model drew — see _orient_extent_pair.
    rects = [e for e in entities if e.get("kind") == "rect"]
    if rects and len(linears) >= 2:
        r = rects[0]
        vals = sorted({d.value for d in linears}, reverse=True)
        # WHAT THE SHEET PRINTS ABOUT ITS OWN SIZE, before guessing at it. The rule below
        # -- the two largest distinct linears -- is an assumption, which is why its
        # dimensions are ranked `extent_guess` (1), the bottom of the table. When the
        # drawing carries an explicit "Overall Width / Overall Height" (or 全幅 / 全高),
        # that is not an assumption: it is the part's size, stated, and it is ranked
        # `ocr_callout` (5).
        #
        # MEASURED 2026-09-11 through the product API on RK01-00-002. The sheet prints
        # "Overall Width: 38 mm" and "Overall Height: 80 mm"; its linears are
        # {38, 80, 8, 12.5, 65, 10, 3}, so the two largest are 80 and **65** -- 65 being
        # the HOLE PITCH. The extent was then settled between that guess and the vision
        # model's proposal, and the job shipped a a plate carrying a "Ø38 hole":
        # the part's own width offered as a bore. `labelled_overall` already reads this
        # and is already tested; it simply was not asked here.
        from factory_kernel.ir_from_constraints import labelled_overall  # circular at module scope

        labelled = labelled_overall(ocr_text or "")
        if labelled:
            w, h = labelled
            extent_dim_source = "ocr_callout"
        elif len(vals) >= 2:
            w, h = _orient_extent_pair(vals[0], vals[1], r)
            extent_dim_source = "extent_guess"
        if labelled or len(vals) >= 2:
            # The size the CALLER's reader already put on this rect, recorded BEFORE the
            # guess below overwrites it. Without this the guess reaches the resolver as
            # the only candidate for the edge and wins an election it stands in alone --
            # which is how, measured 2026-09-07, complex_drawing_1 shipped 2370 x 2162.5
            # (OCR misreads of "(237)" and "62.5") over the 495 x 660 the vision model had
            # read exactly right, and normaldrawing_2 shipped 2018 x 702 for a 110 x 110
            # part. `extent_guess` is ranked 1 precisely because "the two largest numbers
            # on the sheet" is an assumption; it can only lose to a reading if the reading
            # is on the ballot.
            prior_w, prior_h = _positive(r.get("width")), _positive(r.get("height"))
            # A size the NORMALIZER filled from the two largest numbers in the model's
            # answer is the same heuristic OCR ranks `extent_guess`; balloted as `vlm` it
            # outranked the very guess it is (audit 2026-09-24, D5; RK01's 80 x 65, 65
            # being the hole pitch).
            _backfilled = set(
                (data.get("metadata") or {}).get("extent_backfilled") or []
            ) if isinstance(data.get("metadata"), dict) else set()
            _ballot_source = "extent_guess" if r.get("id") in _backfilled else extent_source
            if extent_source and prior_w and prior_h and not labelled:
                already = {
                    str(d.get("target") or "") for d in dimensions if isinstance(d, dict)
                }
                if f"{r['id']}.w" not in already:
                    dimensions.append({
                        "type": "linear", "id": "read_w", "value": prior_w,
                        "target": f"{r['id']}.w", "source": _ballot_source,
                    })
                if f"{r['id']}.h" not in already:
                    dimensions.append({
                        "type": "linear", "id": "read_h", "value": prior_h,
                        "target": f"{r['id']}.h", "source": _ballot_source,
                    })
            # Only WRITE the guess into the entity when nothing better already speaks for
            # that edge. Putting the reading on the ballot is not enough on its own: this
            # merge is the last word for the degraded-VLM path, which never reaches
            # `resolve`, so an overwrite here is final no matter how the ranking would
            # have gone. Measured 2026-09-07: complex_drawing_1 arrived carrying
            # `plate.w = 495 (vlm)` and `plate.h = 660 (vlm)` and still shipped
            # 2162.5 x 2370 -- the resolver would have preferred the reading and was
            # never asked.
            keep_w = False if labelled else _outranks_guess(dimensions, f"{r['id']}.w")
            keep_h = False if labelled else _outranks_guess(dimensions, f"{r['id']}.h")
            if not keep_w and float(r.get("width", 0)) != w:
                r["width"] = w
            if not keep_h and float(r.get("height", 0)) != h:
                r["height"] = h
            # The guess stays on the ballot either way, so `resolve` still sees it and a
            # later operator edit is still measured against it. It simply no longer gets
            # to write itself into the geometry over a reading.
            dimensions.extend(
                [
                    {"type": "linear", "id": "ocr_w", "value": w, "target": f"{r['id']}.w",
                     "source": extent_dim_source},
                    {"type": "linear", "id": "ocr_h", "value": h, "target": f"{r['id']}.h",
                     "source": extent_dim_source},
                ]
            )


    # Hole / circle diameters from φ labels — OCR owns the number (TRUST).
    # Small φ (≤50) → holes; large φ (>50) → disk/flange outline circles.
    if diameters:
        hole_vals = sorted({d.value for d in diameters if 0.8 <= d.value <= 50.0})
        profile_vals = sorted({d.value for d in diameters if d.value > 50.0}, reverse=True)
        circles = [e for e in entities if e.get("kind") == "circle"]
        # A part is at most as large as a sheet of stock; the same bound the labelled
        # outline reader applies. MEASURED 2026-09-11 on KS-225: a misread date stamp
        # became φ20267 and the promotion below built a 20 267 mm disk.
        profile_vals = [v for v in profile_vals if v <= PLAUSIBLE_OUTLINE_MAX_MM]
        # And a rect that already carries a READ extent -- the vision model's own
        # numbers, a labelled overall, an ink span -- is not "diameter-dominant" because
        # one large φ turned up in the text. Promotion discards that reading outright;
        # a lone φ against a fully dimensioned rectangle is not enough to do that.
        rect_is_read = bool(rects) and (
            _outranks_guess(dimensions, f"{rects[0]['id']}.w")
            or _outranks_guess(dimensions, f"{rects[0]['id']}.h")
        )
        # NOR IS AN OUTLINE THE READER DREW CORNER BY CORNER. MEASURED 2026-11-26 on normaldrawing_2's part ①, read
        # from a crop of its own: the model saw the plate's notch and answered a `path`, and the OCR read the
        # handwritten chain `20 | 70` as `2O 70` -- "Ø70". The rectangle rule above did not cover a path, so one
        # misread number replaced the part's drawn outline with a 70 mm disk (the whole page, read as rectangles, kept
        # them). A path or polygon is a shape someone traced; a lone φ is one number.
        drawn_outline = any(e.get("kind") in ("path", "polygon") for e in entities)
        if profile_vals and (rect_is_read or drawn_outline) and len(profile_vals) == 1:
            profile_vals = []
        if profile_vals:
            if not circles:
                # Vision/Pipeline emitted a rect but OCR is diameter-dominant — promote to disk.
                outer = profile_vals[0]
                cx = cy = outer / 2.0
                entities = [
                    {"kind": "circle", "id": "disk", "center": [cx, cy], "diameter": outer},
                    *[
                        {
                            "kind": "circle",
                            "id": ("inner" if i == 0 else "core" if i == 1 else f"ring{i + 1}"),
                            "center": [cx, cy],
                            "diameter": dia,
                        }
                        for i, dia in enumerate(profile_vals[1:4])
                    ],
                ]
                dimensions.append(
                    {"type": "diameter", "id": "ocr_outer", "value": outer, "target": "outer",
                     "source": "ocr_callout"}
                )
                for i, dia in enumerate(profile_vals[1:4]):
                    tid = "inner" if i == 0 else "core" if i == 1 else f"ring{i + 1}"
                    dimensions.append(
                        {"type": "diameter", "id": f"ocr_{tid}", "value": dia, "target": tid,
                         "source": "ocr_callout"}
                    )
                # Retarget extrude to the disk profile when present.
                for op in ops:
                    if op.get("kind") == "extrude":
                        op["profile"] = "disk"
                circles = [e for e in entities if e.get("kind") == "circle"]
            else:
                for i, dia in enumerate(profile_vals):
                    if i < len(circles):
                        circles[i]["diameter"] = dia
                        dimensions.append(
                            {
                                "type": "diameter",
                                "id": f"ocr_circle_{i}",
                                "value": dia,
                                "target": circles[i].get("id") or ("outer" if i == 0 else f"ring{i}"),
                                "source": "ocr_callout",
                            }
                        )
        dval = min(hole_vals) if hole_vals else None
        if dval is not None:
            holes = [f for f in features if f.get("kind") == "hole"]
            if holes:
                # Prefer updating the smallest bolt hole, not a large center bore.
                bolt = min(holes, key=lambda h: float(h.get("diameter") or 1e9))
                # A HOLE MEASURED AT MORE THAN TWICE THE STATED φ IS A DIFFERENT HOLE, not a
                # misread of this one -- the per-hole check below flags it instead. MEASURED
                # 2026-09-24 on 143-260302-5738-NGN page 1: the ink measured the φ22.3 hole
                # at Ø18.92, it was the smallest hole on the part, and `8-4.5キリ` made it
                # Ø4.5. Smaller is still corrected: the vision model writes `diameter: 1`
                # as a placeholder, and the print must replace it (test_merge).
                _bd = float(bolt.get("diameter") or 0)
                _plausible = _bd <= dval * 2.0
                if _plausible and (_bd <= 50.0 or not profile_vals):
                    bolt["diameter"] = dval
                    dimensions.append(
                        {"type": "diameter", "id": "ocr_hole_d", "value": dval, "target": bolt["id"],
                         "source": "ocr_callout"}
                    )
                _check_hole_sizes_against_print(holes, ocr_text, merged)
            elif rects and not circles:
                # Vision missed the hole but OCR found φ — inject centred hole on first plate
                r = rects[0]
                try:
                    cx, cy = (r.get("corner") or [0.0, 0.0])[:2]
                    center = [float(cx) + float(r["width"]) / 2, float(cy) + float(r["height"]) / 2]
                except (KeyError, TypeError, ValueError):
                    center = [0.0, 0.0]
                hid = "h1"
                # The DIAMETER is a reading -- a printed phi the OCR found. The CENTRE is
                # not: it is the middle of the plate, chosen because a hole has to go
                # somewhere. Measured 2026-09-07 on normaldrawing_1, that put a hole at
                # (575, 275) on an a plate whose real holes are four phi-13 and
                # two phi-10 elsewhere, and it reached the STEP indistinguishable from a
                # position read off the sheet.
                features.append({
                    "kind": "hole", "id": hid, "center": center, "diameter": dval,
                    "position_source": "midline_default",
                })
                dimensions.append(
                    {"type": "diameter", "id": "ocr_hole_d", "value": dval, "target": hid,
                     "source": "ocr_callout"}
                )
            elif circles and not holes:
                # Lone small φ on a disk with no features yet — do not overwrite OD.
                pass

    # Extrude height from sheet gauge / t= labels (never outline height).
    if sheet_t is not None and ops:
        for op in ops:
            if op.get("kind") == "extrude":
                # L-profile / formed solids extrude by bracket width — leave alone
                # when a polygon profile is already present.
                profile = str(op.get("profile") or "")
                if profile and any(
                    isinstance(e, dict) and e.get("kind") == "polygon" and e.get("id") == profile
                    for e in entities
                ):
                    continue
                op["height"] = sheet_t
                dimensions.append(
                    {
                        "type": "linear",
                        "id": "ocr_thickness",
                        "value": sheet_t,
                        "target": "thickness",
                        "source": "ocr_callout",
                    }
                )

    merged["entities"] = entities
    merged["features"] = features
    merged["dimensions"] = dimensions
    merged["ops"] = ops

    # Flat plate whose extrude ≈ outline W/H is always wrong (hopper/block bug).
    sanitize_plate_extrude(merged, ocr_text=ocr_text)
    # EUD path often has no extrude op — synthesise one from the OCR sheet gauge
    # (idempotent; skips when an extrude already exists, so the legacy path is untouched).
    ensure_plate_extrude(merged, ocr_text=ocr_text)
    # TRUST: a flat-plate thickness OCR never confirmed is a vision reading, not an
    # authoritative number — flag it so verify raises a hard clarify instead of shipping
    # a quote-ready part with an unconfirmed (possibly fabricated) thickness.
    flag_fabricated_extrude(merged, ocr_text=ocr_text)

    if radii and not diameters:
        clarify.append(
            ClarifyItem(
                code="radius_diameter",
                message_en="OCR found radius (R) labels — confirm diameter vs radius for holes/circles.",
                message_ja="OCRが半径（R）ラベルを検出しました。直径か半径か確認してください。",
            )
        )

    if clarify:
        merged["clarify"] = [*(merged.get("clarify") or []), *[c.model_dump() for c in clarify]]
    return merged, clarify


def _record_text_sources(
    meta: dict[str, Any], chunks: list[Any], ingest_meta: Any
) -> None:
    """Keep the deterministic OCR and the doc lane apart in the RECORD.

    Every number reader here mines one joined string in which the doc lane -- the Qwen
    vision model reading the page into markdown -- sits at chunk 0 beside PaddleOCR's
    chunks, with the chunk `source` thrown away (K-034; audit 2026-09-24, K3). Which
    reader should trust which stream is not decided here: that changes geometry and needs
    a measured run. What IS done is that the two stop being indistinguishable afterwards:

    * ``ocr_only_text`` -- the chunks that did not come from the doc lane;
    * ``text_sources`` -- how many characters each stream contributed, the yield L-018
      says must be recorded beside every score;
    * ``extent_label_source`` -- ``doc_lane`` when a labelled overall size (`Overall
      Width: 1394`) is stated ONLY in the doc lane's text, the case D2 is about.
    """
    lane = ingest_meta.get("doc_markdown_lane") if isinstance(ingest_meta, dict) else None
    ocr_parts: list[str] = []
    doc_parts: list[str] = []
    for c in chunks:
        if not isinstance(c, dict):
            continue
        body = str(c.get("content") or c.get("text") or "")
        if lane and str(c.get("source") or "") == str(lane):
            doc_parts.append(body)
        else:
            ocr_parts.append(body)
    ocr_only = "\n".join(ocr_parts)
    doc_text = "\n".join(doc_parts)
    meta["text_sources"] = {
        "ocr_chars": len(ocr_only), "doc_lane_chars": len(doc_text), "doc_lane": lane or None,
    }
    if doc_parts:
        meta["ocr_only_text"] = ocr_only
        from factory_kernel.ir_from_constraints import labelled_overall  # circular at module scope

        lo, ld = labelled_overall(ocr_only), labelled_overall(doc_text)
        if ld and not lo:
            meta["extent_label_source"] = "doc_lane"
        # THE TWO READERS DISAGREE, AND THE MINERS COULD NOT TELL. The doc lane is the
        # vision model reading the page into markdown; PaddleOCR is deterministic; both
        # were mined as one string, so when they stated different numbers the part got
        # whichever a rule happened to prefer -- KS-452 shipped gauges of 16 and 25 against
        # a stated 3.2 (K-034; audit 2026-09-24, K3). Which reader to trust is not decided
        # here -- on a garbled fax the doc lane is the ONLY thing that reads the hole size
        # -- but a disagreement between them is now recorded and reported, not resolved
        # silently.
        conflicts: dict[str, Any] = {}
        t_ocr = best_sheet_thickness(parse_ocr_dimensions(ocr_only), ocr_only) if ocr_only else None
        t_doc = best_sheet_thickness(parse_ocr_dimensions(doc_text), doc_text)
        if t_ocr and t_doc and abs(t_ocr - t_doc) > 0.05 * max(t_ocr, t_doc):
            conflicts["thickness"] = {"ocr": t_ocr, "doc_lane": t_doc}
        if lo and ld and any(
            abs(float(a) - float(b)) > 0.05 * max(float(a), float(b)) for a, b in zip(lo, ld)
        ):
            conflicts["overall"] = {"ocr": [float(v) for v in lo], "doc_lane": [float(v) for v in ld]}
        if conflicts:
            meta["ocr_doclane_conflict"] = conflicts


def merge_sketch_ir(
    vision_data: dict[str, Any],
    ingest_payload: dict[str, Any],
    *,
    extent_source: str | None = None,
) -> dict[str, Any]:
    """Combine vision SketchIR with ingest OCR text/regions.

    ``extent_source`` is the evidence rank of whoever sized the incoming rect -- the VLM
    lane passes ``"vlm"``. Lanes whose IR already carries sourced extent dimensions (the
    constraint graph does) leave it unset and are unaffected."""
    chunks = ingest_payload.get("chunks") or []
    text = "\n".join(str(c.get("content") or c.get("text") or "") for c in chunks)
    ocr_dims = parse_ocr_dimensions(text)
    # Taken BEFORE the merge: `_apply_ocr_to_ir` writes into the same rect dicts it was
    # given, so afterwards the model's own size is gone from `vision_data` too (D2).
    _sizes_before = {
        str(e.get("id")): (_positive(e.get("width")), _positive(e.get("height")))
        for e in (vision_data.get("entities") or [])
        if isinstance(e, dict) and e.get("kind") == "rect"
    }
    merged, _ = _apply_ocr_to_ir(
        vision_data, ocr_dims, ocr_text=text, extent_source=extent_source
    )
    merged.setdefault("metadata", {})
    if isinstance(merged["metadata"], dict):
        stamp_ocr_text(merged["metadata"], text)
        merged["metadata"]["ocr_dim_count"] = len(ocr_dims)
        merged["metadata"]["hybrid"] = True
        gauge = best_sheet_thickness(ocr_dims, text)
        if gauge is not None:
            merged["metadata"]["sheet_thickness_mm"] = gauge
        # The candidates it chose among, and a conflict when the WINNING tier itself holds
        # two gauges -- the choice between them was `min()`, not evidence (C3). This IR is
        # one part; a joined document is built elsewhere and keeps a gauge per part.
        tiers = sheet_thickness_candidates(ocr_dims)
        winning = next((sorted(set(tiers[t])) for t in ("material", "bare") if tiers[t]), [])
        if any(tiers.values()):
            merged["metadata"]["sheet_thickness_candidates"] = {
                k: sorted(set(v)) for k, v in tiers.items() if v
            }
        if len(winning) > 1 and max(winning) - min(winning) > 0.05 * max(winning):
            merged["metadata"]["gauge_conflict"] = {"values": winning, "used": gauge}
        ingest_meta = ingest_payload.get("metadata")
        _record_text_sources(merged["metadata"], chunks, ingest_meta)
        # A SIZE ONLY THE DOC LANE STATES, OVERWRITING ONE THE MODEL READ DIFFERENTLY. The
        # label is stamped `ocr_callout` and overwrites the rect unconditionally, and the
        # model's own size is left off the ballot -- so the disagreement could never
        # surface (audit 2026-09-24, D2; 407-HX's section-vs-outline confusion). Flagged,
        # not re-ranked: the label is also how 407-HX got its RIGHT extent.
        if merged["metadata"].get("extent_label_source") == "doc_lane":
            for e in merged.get("entities") or []:
                prev = _sizes_before.get(str(e.get("id"))) if isinstance(e, dict) else None
                if prev is None:
                    continue
                pw, ph = prev
                nw, nh = _positive(e.get("width")), _positive(e.get("height"))
                if pw and ph and nw and nh and (
                    abs(pw - nw) > 0.05 * max(pw, nw) or abs(ph - nh) > 0.05 * max(ph, nh)
                ):
                    merged["metadata"]["extent_label_conflict"] = {
                        "label": [nw, nh], "model": [pw, ph],
                    }
                    break
        if isinstance(ingest_meta, dict):
            lane = ingest_meta.get("doc_markdown_lane")
            if lane:
                merged["metadata"]["doc_markdown_lane"] = lane
                fugu = merged["metadata"].setdefault("fugu", {})
                if isinstance(fugu, dict):
                    fugu["doc_lane"] = lane
            doc_md = ingest_meta.get("doc_markdown")
            if isinstance(doc_md, dict):
                merged["metadata"]["doc_markdown"] = doc_md
            # Deterministic circle-detection topology signal (count + positions),
            # stamped upstream by the pipeline. Carried onto the IR so verify can
            # cross-check the VLM's hole count and injection can place missed holes.
            if ingest_meta.get("cv_circle_count") is not None:
                merged["metadata"]["cv_circle_count"] = ingest_meta["cv_circle_count"]
            if isinstance(ingest_meta.get("cv_circles"), list):
                merged["metadata"]["cv_circles"] = ingest_meta["cv_circles"]

    # Advisory manufacturing metadata + angle semantic dims from OCR (never geometry).
    mfg_ocr = parse_ocr_manufacturing(text)
    mfg = merged.get("manufacturing") if isinstance(merged.get("manufacturing"), dict) else {}
    if mfg_ocr["thread_specs"]:
        existing = list(mfg.get("thread_specs") or [])
        for t in mfg_ocr["thread_specs"]:
            if t not in existing:
                existing.append(t)
        mfg["thread_specs"] = existing
    if mfg_ocr["surface_finish"] and not mfg.get("surface_finish"):
        mfg["surface_finish"] = mfg_ocr["surface_finish"]
    if mfg_ocr["heat_treatment"] and not mfg.get("heat_treatment"):
        mfg["heat_treatment"] = mfg_ocr["heat_treatment"]
    if mfg:
        merged["manufacturing"] = mfg
    if mfg_ocr["angles"]:
        dims = list(merged.get("dimensions") or [])
        existing_ids = {str(d.get("id")) for d in dims if isinstance(d, dict)}
        for i, a in enumerate(mfg_ocr["angles"]):
            did = f"ocr_angle{i + 1}"
            if did not in existing_ids:
                dims.append({"type": "dimension", "dim_type": "angular", "id": did,
                             "value": a, "target": "", "source": "ocr"})
        merged["dimensions"] = dims
    return merged
