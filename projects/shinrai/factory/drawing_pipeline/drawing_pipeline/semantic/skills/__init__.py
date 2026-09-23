"""Skill bundle for Stage 5. Unknown name is KeyError.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

from pathlib import Path

BUNDLE = (
    "sku_cad_extraction",
    "dimensions",
    "holes",
    "hole_patterns",
    "slots",
    "chamfers",
    "fillets",
    "counterbores",
    "countersinks",
    "threads",
    "tolerances",
    "views",
    "relationships",
    "manufacturing",
    "welding",
    "reference_dimensions",
    "handwriting",
    "title_block",
    "handedness",
    "ordinate",
    "flat_pattern",
    "parametric_template",
    "japanese_engineering",
)

_INDEX = {name: True for name in BUNDLE}
_RULE = (
    "`4-φ12` means four instances of diameter 12. It does **not** mean four holes exist.\n"
    "Find the corresponding geometry evidence. Where correspondence cannot be established, say so and preserve the uncertainty.\n"
    "Never invent geometry the evidence does not contain.\n"
)

JOBS = {
    "sku_cad_extraction": "Select the part-defining OCR and geometry ids using the former SKU checklist.",
    "dimensions": "Name which OCR row is a driving dimension. Do not re-bind φ12.",
    "holes": "A linked circle is a hole. Cite its id. Do not write a centre.",
    "hole_patterns": "`4-φ12` plus four same-radius members is one hole_pattern, count 4.",
    "slots": "長穴 / obround. Cite the slot id.",
    "chamfers": "面取り · 2-C5 · C40. Keep original_text.",
    "fillets": "Corner R, never a hole's R.",
    "counterbores": "座ぐり. Cite the hole id.",
    "countersinks": "皿. Cite the hole id.",
    "threads": "M8 · 2-M6 深10. Designation on the hole id, not a helix.",
    "tolerances": "Do not invent a tolerance band.",
    "views": "第三角法 / A矢視 as view ids. No new bbox.",
    "relationships": "Propose concentric · tangent · parallel · symmetric as id pairs.",
    "manufacturing": "レーザー · 曲げ as notes on the part id.",
    "welding": "溶接 · 裏側M5N溶接 · weld-stud holes.",
    "reference_dimensions": "(46) is REFERENCE, never driving.",
    "handwriting": "Struck printed values are not driving. Handwritten values are corrections.",
    "title_block": "番号 · 部品名称 · 材質 · 数量 · 図番 · 尺度. Do not override a boxed ×4.",
    "handedness": "勝手違い confirms a mirror. Do not invent a second outline.",
    "ordinate": "Baseline from one datum. Do not sum a chain.",
    "flat_pattern": "展開 is a view of the blank, not a second part.",
    "parametric_template": "The outline is not the part. Do not bind a diameter.",
    "japanese_engineering": "Preserve original Japanese. Never pre-translate. 曲げ · キリ · リーマ · 長穴 · 面取り · 穴 · 板厚 · P.C.D.",
}

BRIEFS = {
    "sku_cad_extraction": (
        "Every page carrying a drawn manufacturing part.",
        "Measured geometry ids and exact OCR ids for overall size, thickness and features.",
        "Do not write coordinates or restore model-owned SketchIR.",
    ),
    "dimensions": (
        "An OCR row that states a size on geometry already in the package.",
        "The OCR id as `linked_ocr`, the measured entity as `geometry_refs`, "
        "the stated magnitude as `value_mm` with `value_source: read`, and "
        "`role` when the row names the overall width, height or thickness.",
        "Do not re-bind φ12. Do not convert, scale or infer a value — only a "
        "number printed on the sheet. Stage 3 owns where the line is.",
    ),
    "holes": (
        "A circle linked to a hole callout (φ, 穴).",
        "The hole id, and the callout's stated `diameter_mm` with "
        "`value_source: read` when the sheet prints one.",
        "Not a boss. Not a radius callout. Do not write a centre — a stated "
        "diameter says how big, never where.",
    ),
    "hole_patterns": (
        "`4-φ12` plus four `same_radius` / `rectangular_arrangement` members.",
        "One `hole_pattern`, count 4, `geometry_refs` those four hole ids, `linked_ocr` the callout.",
        "Do not emit four extra holes. Count is the callout, not a discovered inventory.",
    ),
    "slots": (
        "長穴 / obround already in the package.",
        "The slot id.",
        "Do not invent a slot from two holes.",
    ),
    "chamfers": (
        "面取り · 2-C5 · C40 on an edge already in the package.",
        "The edge id. Keep `original_text`.",
        "Do not pre-translate. Do not write a new bbox.",
    ),
    "fillets": (
        "Corner R on an outline vertex.",
        "The corner / outline id.",
        "Never steal a hole's R.",
    ),
    "counterbores": (
        "座ぐり on a hole already in the package.",
        "The hole id.",
        "Do not invent a second diameter.",
    ),
    "countersinks": (
        "皿 on a hole already in the package.",
        "The hole id.",
        "Do not invent a second diameter.",
    ),
    "threads": (
        "M8 · 2-M6 深10 on a hole already in the package.",
        "The hole id plus the designation as linked OCR.",
        "Not a helix. Do not invent pitch geometry.",
    ),
    "tolerances": (
        "An explicit band on a dimension already in the package (φ12H7 is rare).",
        "The dimension / hole id.",
        "Do not invent ISO 2768. That is Stage 7 tables when none is stated.",
    ),
    "views": (
        "第三角法 / A矢視 naming a view already in the package.",
        "The view id.",
        "No new bbox.",
    ),
    "relationships": (
        "Spatial evidence (concentric · tangent · parallel · symmetric) plus the picture.",
        "Id pairs. Stage 6 stores them.",
        "Do not invent a relationship the spatial pool does not seed.",
    ),
    "manufacturing": (
        "レーザー · 曲げ as notes on a part already labelled.",
        "The part id.",
        "Not geometry. Do not add a bend line the ink did not draw.",
    ),
    "welding": (
        "溶接 · 裏側M5N溶接 · weld-stud holes.",
        "The hole or part id the note names.",
        "Do not invent stud positions.",
    ),
    "reference_dimensions": (
        "A parenthesised value such as `(46)` beside a driving size.",
        "The OCR id, tagged reference, not driving.",
        "Must not become a driving dimension feature.",
    ),
    "handwriting": (
        "Struck printed value plus a handwritten replacement.",
        "Struck OCR is not driving. Handwritten OCR is a correction.",
        "Do not drop the handwritten value. Do not let the struck value drive.",
    ),
    "title_block": (
        "番号 · 部品名称 · 材質 · 数量 · 図番 · 尺度 in the title block.",
        "The title-block OCR ids.",
        "Do not override a boxed ×4 quantity Stage 4 already read.",
    ),
    "handedness": (
        "勝手違い on a part Stage 4 already marked handed.",
        "The part id. Confirm the mirror.",
        "Do not invent a second outline.",
    ),
    "ordinate": (
        "A baseline from one datum with stacked sizes.",
        "The datum id and the OCR ids along the chain.",
        "Do not sum the chain.",
    ),
    "flat_pattern": (
        "展開 naming a view of the blank.",
        "The view id of the blank.",
        "Not a second part.",
    ),
    "parametric_template": (
        "A generic outline whose real sizes live in a table.",
        "The table OCR ids. The outline is the template, not the part.",
        "Do not bind a diameter from the template ink.",
    ),
    "japanese_engineering": (
        "JIS vocabulary on the sheet: 曲げ · キリ · リーマ · 長穴 · 面取り · 穴 · 板厚 · P.C.D.",
        "Keep `original_text`. Feature type in English is allowed; the source string stays Japanese.",
        "Never pre-translate. Test 4 is 面取り verbatim.",
    ),
}


def _render(name):
    when, cite, never = BRIEFS[name]
    return (
        f"# {name}\n\n"
        f"{JOBS[name]}\n\n"
        f"## When\n{when}\n\n"
        f"## Cite\n{cite}\n\n"
        f"## Never\n{never}\n\n"
        f"{_RULE}"
        f"{_VALUES}"
        "Cite in geometry_refs and linked_ocr ids only.\n"
        "Do not write bbox, center, points, x, y, cx, cy, width_px, height_px "
        "or radius_px. You do not know where anything is; the ink lane does.\n"
    )


#: THE ONE INSTRUCTION THAT WAS MISSING. Every brief used to end with
#: "do not write millimetres" and `diameter_mm` was refused by the schema,
#: so a reader that had correctly read `9 × 30 × t2` off `596-BIN` had no
#: field to answer in and the IR shipped with no sized feature.
#:
#: The permission is narrow on purpose: a value is reportable when it is
#: WRITTEN on the sheet and the reader can name the row it read it from.
#: A value without `linked_ocr` cannot be ranked against the ink in S5 and
#: is a guess wearing a number's clothes.
_VALUES = (
    "Report a number you READ on the sheet in its own field — value_mm, "
    "diameter_mm, thickness_mm, pitch_mm, pcd_mm, corner_radius_mm or "
    "quantity — with value_source set to `read` and linked_ocr naming the "
    "row you read it from.\n"
    "Do not compute, scale, convert or estimate a value. If the sheet does "
    "not state it, leave the field out; the ink lane measures it.\n"
)


def bundle():
    return BUNDLE


def load(name):
    _INDEX[name]
    path = Path(__file__).resolve().parent / f"{name}.md"
    return _READ[path.is_file()](path)


def _read(path):
    return path.read_text(encoding="utf-8")


def _missing(_path):
    return ""


_READ = {True: _read, False: _missing}
