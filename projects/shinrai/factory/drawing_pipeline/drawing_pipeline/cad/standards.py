"""Stage 7 standards lookups. Tables are data. Unknown callouts contribute nothing.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

ISO 2768 / JIS B 0405 中級 is the common path. ISO 286 fires only when a
fit letter is stated. Threads are ISO 261/965. JIS キリ/リーマ stay
count × diameter. ISO 1101 and ISO 1302 are not modules.
"""
from __future__ import annotations

import re

# ISO 261 coarse pitch (mm) by major diameter.
PITCH_MM = {
    1.6: 0.35,
    2: 0.4,
    2.5: 0.45,
    3: 0.5,
    3.5: 0.6,
    4: 0.7,
    5: 0.8,
    6: 1.0,
    8: 1.25,
    10: 1.5,
    12: 1.75,
    14: 2.0,
    16: 2.0,
    18: 2.5,
    20: 2.5,
    22: 2.5,
    24: 3.0,
    27: 3.0,
    30: 3.5,
    36: 4.0,
}

# ISO 965 recommended tap drills. M12 is 10.3 in this corpus (Test 19).
TAP_DRILL_MM = {
    3: 2.5,
    4: 3.3,
    5: 4.2,
    6: 5.0,
    8: 6.75,
    10: 8.5,
    12: 10.3,
    16: 14.0,
    20: 17.5,
    24: 21.0,
}

# ISO 2768-f / m / c (JIS B 0405 精級 / 中級 / 粗級) linear: (upper_mm, ±tol_mm).
ISO_2768_F = (
    (3.0, 0.05),
    (6.0, 0.05),
    (30.0, 0.1),
    (120.0, 0.15),
    (400.0, 0.2),
    (1000.0, 0.3),
    (2000.0, 0.5),
    (4000.0, 0.8),
)
ISO_2768_M = (
    (3.0, 0.1),
    (6.0, 0.1),
    (30.0, 0.2),
    (120.0, 0.3),
    (400.0, 0.5),
    (1000.0, 0.8),
    (2000.0, 1.2),
    (4000.0, 2.0),
)
ISO_2768_C = (
    (3.0, 0.2),
    (6.0, 0.3),
    (30.0, 0.5),
    (120.0, 0.8),
    (400.0, 1.2),
    (1000.0, 2.0),
    (2000.0, 3.0),
    (4000.0, 4.0),
)
GRADES = {
    "精級": ISO_2768_F,
    "fine": ISO_2768_F,
    "f": ISO_2768_F,
    "中級": ISO_2768_M,
    "medium": ISO_2768_M,
    "m": ISO_2768_M,
    "粗級": ISO_2768_C,
    "coarse": ISO_2768_C,
    "c": ISO_2768_C,
}
GRADE_NAME = {
    "精級": "精級",
    "fine": "精級",
    "f": "精級",
    "中級": "中級",
    "medium": "中級",
    "m": "中級",
    "粗級": "粗級",
    "coarse": "粗級",
    "c": "粗級",
}

# ISO 286: (upper of size class, (upper_deviation_mm, lower_deviation_mm)).
ISO_286_H7 = (
    (6.0, (0.012, 0.0)),
    (10.0, (0.015, 0.0)),
    (18.0, (0.018, 0.0)),
    (30.0, (0.021, 0.0)),
    (50.0, (0.025, 0.0)),
)
ISO_286_G6 = (
    (18.0, (-0.006, -0.017)),
    (30.0, (-0.007, -0.020)),
)
ISO_286 = {"H7": ISO_286_H7, "G6": ISO_286_G6}

_THREAD = re.compile(
    r"(?:(?P<count>\d+)[-−])?M(?P<dia>\d+(?:\.\d+)?)"
    r"(?:\s*[x×]\s*(?P<pitch>\d+(?:\.\d+)?))?"
    r"(?:\s*深(?P<depth>\d+(?:\.\d+)?))?",
    re.I,
)
_KIRI = re.compile(r"(?:(?P<count>\d+)[-−])?(?P<dia>\d+(?:\.\d+)?)\s*キリ")
_REAM = re.compile(r"(?:(?P<count>\d+)[-−])?(?P<dia>\d+(?:\.\d+)?)\s*リーマ")
_FIT = re.compile(r"[φΦ∅]?\s*(?P<dia>\d+(?:\.\d+)?)\s*(?P<fit>[HGhg]\d+)")
_SIZE = re.compile(r"[φΦ∅]?\s*(?P<dia>\d+(?:\.\d+)?)")
_GRADE = re.compile(r"(精級|中級|粗級)")


def standards(dimensions=(), **_k):
    rows = _ROWS[isinstance(dimensions, dict)](dimensions)
    return tuple(row for row in (_one(item) for item in rows) if row)


def _from_ir(body):
    return {True: lambda: tuple(body["dimensions"] or ()), False: lambda: (body,)}["dimensions" in body]()


def _as_seq(body):
    return tuple(body or ())


_ROWS = {True: _from_ir, False: _as_seq}


#: Business text carries numbers and is not dimensional. `_SIZE` matches ANY
#: number and `_general` is the catch-all every unmatched row falls into, so
#: without this the title block becomes toleranced geometry: measured on
#: `596-BIN`, `2026年07月02日` resolved to a 2026 mm feature with a ±2.0 band,
#: and the fax header `0369043998` reached the tolerance table at all.
#:
#: Refused by MARKER, never by magnitude. A drawing may legitimately state
#: 2026 mm, so no number is rejected for being large — only for sitting next
#: to a telephone, a postcode, a date or a page counter. This is the SKU
#: checklist's rule 2/3, which had no home in this tree.
#:
#: THE COSTS ARE NOT SYMMETRIC, SO THIS UNDER-FILTERS ON PURPOSE. Refusing a
#: real callout loses a dimension the part needs; admitting a junk one costs a
#: tolerance row nobody reads. Two patterns were caught doing the expensive
#: kind and were tightened: a bare `様` also matches 仕様 (SPECIFICATION), so
#: `仕様 t3.2` — a gauge — was being thrown away; and `No.` matched `No.5 穴`,
#: which reads as a numbered hole. When in doubt, let it through.
BUSINESS = (
    re.compile(r"TEL|FAX|℡|PHONE|MOBILE", re.I),
    re.compile(r"〒"),
    re.compile(r"\d{4}\s*年|\d{1,2}\s*月\s*\d{1,2}\s*日"),          # a date
    re.compile(r"\d{1,2}\s*[:：]\s*\d{2}"),                          # a clock time
    re.compile(r"\d{2,4}\s*[-−ー]\s*\d{3,4}\s*[-−ー]\s*\d{4}"),      # a phone number
    re.compile(r"\d{7,}"),                                           # a fax id / account no
    re.compile(r"ページ|PAGE\s*\d", re.I),                           # a page counter
    re.compile(r"御中|株式会社|有限会社|(?<!仕)様"),                  # an addressee
)


def _is_business(text):
    return any(pattern.search(text) for pattern in BUSINESS)


def _matched(item, text):
    hits = tuple((pattern.search(text), fn) for pattern, fn in _KINDS)
    matched = tuple((found, fn) for found, fn in hits if found)
    return {True: lambda: matched[0][1](matched[0][0], item), False: lambda: None}[len(matched) > 0]()


def _refused(_item, _text):
    return None


_BUSINESS = {True: _refused, False: _matched}


def _one(item):
    text = _text(item)
    return _BUSINESS[_is_business(text)](item, text)


def _text(item):
    return str(
        item.get("original_text")
        or item.get("text")
        or item.get("normalized_text")
        or ""
    )


def _thread(found, _item):
    dia = float(found.group("dia"))
    pitch_g = found.group("pitch")
    count_g = found.group("count")
    depth_g = found.group("depth")
    key = int(dia)
    pitch_mm = {True: lambda: float(pitch_g), False: lambda: PITCH_MM.get(key)}[pitch_g is not None]()
    tap = TAP_DRILL_MM.get(key)
    row = {
        "callout": found.group(0).strip(),
        "standard": "ISO 261/965",
        "kind": "thread",
        "nominal_mm": dia,
        "pitch_mm": pitch_mm,
        "tap_drill_mm": tap,
        **{True: lambda: {"count": int(count_g)}, False: lambda: {}}[count_g is not None](),
        **{True: lambda: {"depth_mm": float(depth_g)}, False: lambda: {}}[depth_g is not None](),
    }
    return {True: lambda: row, False: lambda: None}[pitch_mm is not None and tap is not None]()


def _kiri(found, _item):
    count_g = found.group("count")
    return {
        "callout": found.group(0).strip(),
        "standard": "JIS",
        "kind": "through_drill",
        "diameter_mm": float(found.group("dia")),
        "count": {True: int, False: lambda _g: 1}[count_g is not None](count_g),
    }


def _ream(found, _item):
    count_g = found.group("count")
    return {
        "callout": found.group(0).strip(),
        "standard": "JIS",
        "kind": "reamed",
        "diameter_mm": float(found.group("dia")),
        "count": {True: int, False: lambda _g: 1}[count_g is not None](count_g),
    }


def _pair(band):
    """`ISO_286_H7` stops at 50 mm, so a `φ60H7` bore ran `_band` off the end
    and then unpacked the result. Absence is two Nones, and `validate._row_ok`
    already tests `upper is not None and lower is not None`."""
    return {True: lambda: band, False: lambda: (None, None)}[band is not None]()


def _fit(found, _item):
    dia = float(found.group("dia"))
    fit = found.group("fit").upper()
    upper, lower = _pair(_band(dia, ISO_286[fit]))
    return {
        "callout": found.group(0).strip(),
        "standard": "ISO 286",
        "kind": "fit",
        "fit": fit,
        "nominal_mm": dia,
        "upper_mm": upper,
        "lower_mm": lower,
    }


def _general(found, item):
    dia = float(item.get("value_mm") or found.group("dia"))
    grade = _grade(item)
    return {
        "callout": found.group(0).strip(),
        "standard": "ISO 2768 / JIS B 0405",
        "kind": "general",
        "grade": grade,
        "nominal_mm": dia,
        "tolerance_mm": _band(dia, GRADES.get(grade) or ISO_2768_M),
    }


def _grade(item):
    found = _GRADE.search(_text(item))
    key = item.get("grade") or {True: lambda: found.group(1), False: lambda: None}[found is not None]() or "中級"
    return GRADE_NAME.get(key) or "中級"


def _band(nominal, table):
    """A lookup that runs off the end of a table returns NO ROW, never `hits[0]`.

    MEASURED 2026-09-21: `596-BIN` died here after twelve minutes of reading,
    writing no IR and no verify report. `hits` was empty because the nominal
    was **0369043998** — the fax header printed across the top of the sheet —
    and ISO 2768 legitimately stops at 4000 mm. The table was right;
    subscripting its empty answer was not.

    Both call sites already cope with absence, and so does `validate._row_ok`,
    which falls back to `_tol(stated)` when no band resolved."""
    hits = tuple(val for hi, val in table if nominal <= hi)
    return {True: lambda: hits[0], False: lambda: None}[len(hits) > 0]()


_KINDS = (
    (_THREAD, _thread),
    (_KIRI, _kiri),
    (_REAM, _ream),
    (_FIT, _fit),
    (_SIZE, _general),
)
