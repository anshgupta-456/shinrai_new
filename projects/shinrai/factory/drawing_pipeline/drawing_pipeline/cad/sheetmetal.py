"""Stage 7 sheet-metal arithmetic. K comes from the table. No OCCT.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

BA  = (π/180) · A · (R + K·T)
OSSB = (R + T) · tan(A/2)
BD  = 2·OSSB − BA
flat = Σ outside flanges − Σ BD

Thickness, material, bends and flanges are harvested from the IR and
package when the caller does not pass them. Millimetres are never invented
from pixels.
"""
from __future__ import annotations

import math
import re

from drawing_pipeline.cad.k_factor import lookup as k_lookup

_NOTE = re.compile(
    r"(?P<t>\d+(?:\.\d+)?)\s*t\s*[x×]\s*(?P<w>\d+(?:\.\d+)?)\s*[x×]\s*(?P<l>\d+(?:\.\d+)?)",
    re.I,
)
_GAUGE = re.compile(r"(?:^|[^\d.])t\s*=?\s*(\d+(?:\.\d+)?)", re.I)
_MAT = re.compile(r"(SPHC|SPCC|A5052|アルミニウム|アルミ)", re.I)
_MAT_KEY = {"SPHC": "SPHC", "SPCC": "SPCC", "A5052": "A5052", "アルミニウム": "AL", "アルミ": "AL"}
_R = re.compile(r"R\s*(\d+(?:\.\d+)?)\s*曲げ")
_DIR = re.compile(r"(山曲げ|谷曲げ)")


def sheetmetal(ir=None, package=None, **kw):
    body = {**(package or {}), **(ir or {}), **kw}
    notes = _notes(package or {})
    parsed = _parse(body.get("blank_note") or _blank_text(notes))
    thickness = float(body.get("thickness_mm") or parsed.get("thickness_mm") or _gauge(notes) or 0.0)
    material = body.get("material") or _material(notes) or "SPHC"
    flanges = _flanges(body)
    bends = _directed(_bends(body, notes), notes)
    radius = {True: lambda: float(bends[0].get("radius_mm") or thickness), False: lambda: thickness}[len(bends) > 0]()
    rt = {True: lambda: radius / thickness, False: lambda: 1.0}[thickness > 0]()
    k = k_lookup(material, rt)
    computed = tuple(_bend(item, thickness, k) for item in bends)
    length = parsed.get("length_mm")
    flat = _flat_length(length, flanges, computed)
    sized = {True: lambda: {"thickness_mm": parsed["thickness_mm"], "width_mm": parsed["width_mm"], "length_mm": parsed["length_mm"]}, False: lambda: {"thickness_mm": thickness}}[length is not None]()
    formed = {True: lambda: sum(flanges), False: lambda: None}[len(flanges) > 0]()
    return {
        "bends": computed,
        "flat_length_mm": flat,
        "formed_length_mm": formed,
        "k_factor": k,
        "status": "proposed",
        "material": material,
        "flanges_mm": flanges,
        **sized,
    }


def _flat_length(length, flanges, computed):
    """`sum(flanges) - sum(bd)` is a blank length only when flanges were
    harvested. With none it returns the negated bend deduction — measured
    at -5.7 mm, which nothing downstream rejected."""
    derived = sum(flanges) - sum(item["bd_mm"] for item in computed)
    usable = len(flanges) > 0 and derived > 0.0
    return {
        True: lambda: length,
        False: lambda: {True: lambda: derived, False: lambda: None}[usable](),
    }[length is not None]()


def _notes(package):
    pages = tuple(package.get("pages") or ())
    return tuple(item for page in pages for item in tuple(page.get("page_notes") or ()) + tuple(page.get("ocr") or ()))


def _text(item):
    return str(item.get("text") or item.get("original_text") or item.get("normalized_text") or "")


def _blank_text(notes):
    hits = tuple(match for match in (_NOTE.search(_text(item)) for item in notes) if match)
    return {True: lambda: hits[0].group(0), False: lambda: ""}[len(hits) > 0]()


def _gauge(notes):
    hits = tuple(match for match in (_GAUGE.search(_text(item)) for item in notes) if match)
    return {True: lambda: float(hits[0].group(1)), False: lambda: None}[len(hits) > 0]()


def _material(notes):
    hits = tuple(match for match in (_MAT.search(_text(item)) for item in notes) if match)
    raw = {True: lambda: hits[0].group(1), False: lambda: None}[len(hits) > 0]()
    return {True: lambda: _MAT_KEY.get(raw) or _MAT_KEY.get(raw.upper()) or raw.upper(), False: lambda: None}[raw is not None]()


def _flanges(body):
    given = tuple(body.get("flanges_mm") or ())
    feats = tuple(body.get("features") or ())
    harvested = tuple(row for row in (_feat_flanges(item) for item in feats) if row)
    picked = {True: lambda: harvested[0], False: lambda: ()}[len(harvested) > 0]()
    return {True: lambda: given, False: lambda: picked}[len(given) > 0]()


def _feat_flanges(item):
    flanges = (item.get("params") or {}).get("flanges_mm")
    return {True: lambda: tuple(flanges), False: lambda: None}[bool(flanges)]()


def _bends(body, notes):
    given = tuple(body.get("bends") or ())
    feats = tuple(body.get("features") or ())
    harvested = tuple(row for row in (_feat_bend(item) for item in feats) if row)
    noted = _note_bends(notes)
    fallback = {True: lambda: harvested, False: lambda: noted}[len(harvested) > 0]()
    return {True: lambda: given, False: lambda: fallback}[len(given) > 0]()


def _feat_bend(item):
    params = item.get("params") or {}
    return {
        True: lambda: {
            "angle_deg": float(params.get("angle_deg") or 90.0),
            "radius_mm": float(params.get("radius_mm") or 0.0),
            # Rebuilding the row dropped the position, and WHERE a bend is
            # decides three things: whether the solid can be formed, whether
            # a BEND line can be drawn on the flat pattern, and whether the
            # unfold round-trip can run. None stays None — never guessed.
            "position_mm": params.get("position_mm"),
            "id": item.get("id"),
        },
        False: lambda: None,
    }[item.get("feature_type") == "bend"]()


def _note_bends(notes):
    text = " ".join(_text(item) for item in notes)
    found = _R.search(text)
    radius = {True: lambda: float(found.group(1)), False: lambda: None}[found is not None]()
    extra = {True: lambda: {"radius_mm": radius}, False: lambda: {}}[radius is not None]()
    one = {"angle_deg": 90.0, **extra}
    return {
        True: lambda: (one, one),
        False: {True: lambda: (one,), False: lambda: ()}["L曲げ" in text],
    }["Z曲げ" in text]()


def _parse(text):
    found = _NOTE.search(text or "")
    return {True: _note_row, False: lambda _found: {}}[found is not None](found)


def _note_row(found):
    return {
        "thickness_mm": float(found.group("t")),
        "width_mm": float(found.group("w")),
        "length_mm": float(found.group("l")),
    }


def _directed(bends, notes):
    text = " ".join(_text(item) for item in notes)
    found = _DIR.search(text)
    harvested = {True: lambda: found.group(1), False: lambda: None}[found is not None]()
    return tuple(_dir_one(item, harvested) for item in bends)


def _dir_one(item, harvested):
    chosen = {True: lambda: item.get("direction"), False: lambda: harvested}[item.get("direction") is not None]()
    return {**item, "direction": chosen}


def _bend(item, thickness, k):
    angle = float(item.get("angle_deg") or 0.0)
    radius = float(item.get("radius_mm") or thickness)
    ba = (math.pi / 180.0) * angle * (radius + k * thickness)
    ossb = (radius + thickness) * math.tan(math.radians(angle / 2.0))
    return {**item, "ba_mm": ba, "ossb_mm": ossb, "bd_mm": 2.0 * ossb - ba, "k_factor": k, "direction": item.get("direction")}
