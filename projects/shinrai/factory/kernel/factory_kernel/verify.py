"""Deterministic verify gates for SketchIR extraction quality.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from typing import Any, Literal

from factory_kernel.emit_openscad import emit_openscad
from factory_kernel.emit_cadquery import emit_cadquery
from factory_kernel.emit_dxf import emit_dxf
from factory_kernel.feature_datums import datum_clarify
from factory_kernel.reproject import ReprojectionReport


def reprojection_gate_mode() -> str:
    """``advisory`` (default) or ``hard``.

    §6's threshold (``MIN_VIEW_IOU`` = 0.85) is a starting point chosen against one
    near-miss, not a measurement, and the plan's own instruction is to calibrate it on
    the corpus before quoting a pass rate from it. Until that calibration exists the
    check RUNS and is RECORDED on every job — ``verify_report.reprojection`` stops being
    null — but a mismatch is a warning the operator sees, not a block. Flipping this to
    ``hard`` is the calibration's decision, made once, with the IoU distribution in hand;
    it must never be the default of an unmeasured number.
    """
    import os

    from factory_kernel.switches import switch

    mode = switch("FACTORY_REPROJECTION_GATE", "advisory").strip().lower()
    return "hard" if mode in ("hard", "block", "error", "1", "true") else "advisory"


def reprojection_severity(hard: str) -> str:
    return hard if reprojection_gate_mode() == "hard" else "warn"


def reprojection_issue_code() -> str:
    """``reprojection_mismatch`` when the gate is hard; ``reprojection_mismatch_advisory``
    while it is calibrating.

    Two codes, not one with two severities, because two consumers key on the CODE
    alone: ``_QUOTE_CRITICAL_CODES`` in the API (membership blocks quoting regardless
    of severity — that is its job) and ``clarify_policy.is_hard`` (an unknown code is
    hard, fail-closed). An advisory finding must be visible to the operator and
    invisible to both of those, and only a distinct code achieves that.
    """
    return "reprojection_mismatch" if reprojection_gate_mode() == "hard" else "reprojection_mismatch_advisory"
from factory_kernel.ir import (
    REALIZED_FEATURE_TYPES,
    STRUCTURAL_FEATURE_TYPES,
    PathEntity,
    SketchIR,
    parse_sketch_ir,
)
from factory_kernel.paths import path_geometry_problem
from factory_kernel.merge import parse_ocr_dimensions
from factory_kernel.hole_normalize import holes_off_plate_count
from factory_kernel.tolerance import TOL_MM, build_tolerance_report

PartFamily = Literal["shaft", "plate", "disk", "hopper", "tray", "unknown"]

_SLOT_KEYWORDS = re.compile(r"長穴|スロット|slot|cutout|開口|抜き|window", re.IGNORECASE)
_HOPPER_KEYWORDS = re.compile(r"ホッパー|hopper|シュート|chute|transition", re.IGNORECASE)
_TRAY_KEYWORDS = re.compile(r"トレイ|tray|受け皿|\bpan\b", re.IGNORECASE)

#: 軸 as the name of a shaft -- not inside a word that uses it for something else.
#: MEASURED 2026-09-25 on 143-260702-6003-CAD: a 45 x 23 x 3 aluminium plate named
#: `軸受ホルダースペーサ` (a BEARING-holder spacer) for a `2軸剥離試験機` (a 2-AXIS peel
#: tester) was called a shaft -- `topology_mismatch`, hard, and Pipeline A branches on the
#: family (a shaft is revolved). Left out: 軸受 (bearing), 軸方向 (axial), 軸線 (axis line),
#: 同軸 (coaxial), and an axis named by a number or a letter (2軸, X軸). Kept: 駆動軸,
#: 回転軸, 軸径, a bare 軸 in a part name.
#: Also left out: a fit tolerance. ISO fits call every outer feature a "shaft" -- `軸公差`,
#: `Shaft Tolerance: h7`, `H7 (shaft), H7 (hole)` -- and MEASURED 2026-09-25 on
#: a customer sheet, a set of plates with an h7 fit was called a shaft for it.
SHAFT_KANJI = r"(?<![0-9０-９同XYZxyzＸＹＺ])軸(?!受|方向|線|公差)"
SHAFT_PATTERN = (
    r"hohlwelle|hollow\s*shaft|\bwelle\b|(?<!\()\bshaft\b(?!\s*tol)|stepped\s*shaft|"
    + SHAFT_KANJI + r"|空心"
)

_SHAFT_KEYWORDS = re.compile(SHAFT_PATTERN, re.IGNORECASE)

# Plate / panel / sheet signals — override the "many diameters ⇒ shaft" heuristic.
# PixelRAG often emits hole/view diameters that falsely trip shaft classification.
_PLATE_KEYWORDS = re.compile(
    r"パネル|平板|プレート|板金|片研|板厚|フランジ|"
    r"t\s*=\s*[\d.]+\s*mm|\bplate\b|\bpanel\b|flat\s*bar|sheet\s*metal",
    re.IGNORECASE,
)


@dataclass
class VerifyIssue:
    code: str
    message_en: str
    message_ja: str = ""
    severity: str = "error"  # error | warn


@dataclass
class VerifyReport:
    ok: bool
    part_family: PartFamily
    issues: list[VerifyIssue] = field(default_factory=list)
    score: float = 1.0  # 0..1 higher is better
    #: §6 — the visual closure. ``None`` means the solid was never projected back into
    #: the drawing's views, which is different from "projected and matched"; the
    #: readiness gate must be able to tell those apart.
    reprojection: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "part_family": self.part_family,
            "score": self.score,
            "reprojection": self.reprojection,
            "issues": [
                {
                    "code": i.code,
                    "message_en": i.message_en,
                    "message_ja": i.message_ja,
                    "severity": i.severity,
                }
                for i in self.issues
            ],
        }


def infer_part_family(ocr_text: str, ir: SketchIR | None = None) -> PartFamily:
    """Heuristic part class from OCR labels and IR topology."""
    blob = ocr_text or ""
    if ir and any(op.kind == "loft" for op in ir.ops):
        return "hopper"
    if ir and any(op.kind == "sheet_tray" for op in ir.ops):
        return "tray"
    if _HOPPER_KEYWORDS.search(blob):
        return "hopper"
    if _TRAY_KEYWORDS.search(blob):
        return "tray"
    has_shaft_kw = bool(_SHAFT_KEYWORDS.search(blob))
    has_plate_kw = bool(_PLATE_KEYWORDS.search(blob))

    # Explicit shaft wording wins only when the sheet is not clearly a plate/panel.
    if has_shaft_kw and not has_plate_kw:
        return "shaft"

    if ir:
        has_revolve = any(op.kind == "revolve" for op in ir.ops)
        if has_revolve:
            return "shaft"
        rects = sum(1 for e in ir.entities if e.kind == "rect")
        circles = sum(1 for e in ir.entities if e.kind == "circle")
        # Prefer IR topology: a rect+extrude model is a plate unless shaft keywords
        # alone (no plate/panel wording) say otherwise.
        if rects >= 1 and not has_revolve:
            if has_shaft_kw and not has_plate_kw:
                return "shaft"
            return "plate"
        if circles == 1 and not rects:
            return "disk"

    dims = parse_ocr_dimensions(blob)
    diameters = [d for d in dims if d.kind == "diameter"]
    linears = [d for d in dims if d.kind == "linear"]
    # Many diameters used to force "shaft", but panel drawings often list hole/view
    # diameters (Ø20/40/60) without being turned parts. Require no plate signals.
    if len(diameters) >= 3 and len(linears) >= 1 and not has_plate_kw:
        return "shaft"
    if len(diameters) >= 1 and len(linears) <= 1:
        return "disk"
    if has_plate_kw:
        return "plate"
    return "unknown"


def _ir_has_plate_extrude(ir: SketchIR) -> bool:
    return any(op.kind == "extrude" for op in ir.ops) and any(e.kind == "rect" for e in ir.entities)


def _ir_has_revolve(ir: SketchIR) -> bool:
    return any(op.kind == "revolve" for op in ir.ops)


def _is_single_flat_plate(ir: SketchIR) -> bool:
    return (
        len(ir.entities) == 1
        and ir.entities[0].kind == "rect"
        and not ir.features
        and not any(op.kind == "revolve" for op in ir.ops)
    )


def _is_single_disk(ir: SketchIR) -> bool:
    return (
        len(ir.entities) == 1
        and ir.entities[0].kind == "circle"
        and not ir.features
        and not any(op.kind == "revolve" for op in ir.ops)
    )


# Multi-instance feature callouts: "4-ø7", "2-M8", "3-Φ12", "4 x φ6" — a strong
# signal the drawing has a hole pattern the model must reproduce. Do NOT match bare
# "154 x 70" plate dimensions (the trailing `\d` alternative caused ~226 false positives).
_MULTI_FEATURE_CALLOUT = re.compile(
    r"(\d+)\s*[-xX×]\s*(?:[øØΦφ]\s*\d*(?:\.\d+)?|M\d+(?:\.\d+)?|R\d+(?:\.\d+)?)",
)
#: A RADIUS is not a hole. This count is compared against `_ir_feature_count`, which
#: counts HOLE features only, so every `n-Rd` on the sheet inflated the expectation and
#: reported an underfit that no amount of correct modelling could satisfy. MEASURED
#: 2026-09-11 on RK01-00-002, a a plate with FOUR holes: `4-R3` (its corner radii)
#: made the expectation 12 against a true 4, and the operator was told to trace holes
#: that are corners.
_RADIUS_CALLOUT = re.compile(r"(\d+)\s*[-xX×]\s*R\d+")


def _callout_token(raw: str) -> str:
    """A callout identified by what it SAYS, not by how it was typed.

    The doc lane writes a callout and then glosses it -- `2-Ø6 (2 x Ø6)` -- so keying
    the de-duplication on the literal text counted one statement twice: `2-Ø` and
    `2 x Ø` are different strings. MEASURED 2026-09-11 on RK01-00-002, whose four
    holes were expected to be eight. The separator glyph and the spelling of the
    diameter sign carry no meaning, so neither may carry identity.
    """
    token = re.sub(r"\s+", "", raw).upper()
    token = re.sub(r"[-X×]", "|", token)
    return re.sub(r"[ØøΦφ]", "Ø", token)


# Whether the part is BENT is asked in three places -- this verifier, the degraded
# vision lane and the CAD-J repair -- and `_SHEET_METAL_KEYWORDS` used to be a fourth,
# looser answer that matched part-name nouns like `bracket`. It is retired: every
# asker now calls `cad_j_repair.bend_evidence`, which carries the rule and the
# measurements behind it. Do not reintroduce a second vocabulary here.

# Numbered part callouts on one sheet: "1. 77", "2. BOX", "① 部品",
# PixelRAG markdown: "### 3.1 Item ①: L-Bracket", "*Label: ① L型*"
#: A numbered LIST ITEM has WORDS after its numeral. `50.0` at the start of a line is
#: a dimension, not item fifty (`(?!\d)`), and `40.  ----` is a ruler in an ASCII
#: table, not a part (a letter, digit or CJK character must follow). MEASURED 2026-09-13 on
#: 590-260625-9253-MH: three such lines, a one-part plate blocked as multi-part.
#: `part_family._MULTI` asks the same question with the same guards; a test holds
#: the two to one answer.
_LABELED_PART_LINE = re.compile(
    r"(?:^|\n)\s*(?:[①②③④⑤⑥⑦⑧⑨⑩]|\d{1,2})\s*[\.\)、](?!\d)\s*"
    r"(?=[^\n]{0,12}[A-Za-z0-9\u3040-\u30ff\u4e00-\u9fff])[^\n]{1,40}",
    re.MULTILINE,
)
_LABELED_PART_MARKDOWN = re.compile(
    r"(?:Item\s*)?([①②③④⑤⑥⑦⑧⑨⑩])\s*[:：]|Label:\s*([①②③④⑤⑥⑦⑧⑨⑩])|"
    r"(?:^|\n)\s*#+\s*\d+(?:\.\d+)*\s*Item\s*([①②③④⑤⑥⑦⑧⑨⑩])",
    re.IGNORECASE | re.MULTILINE,
)


#: A part named in WORDS with a number after it -- `Part 1`, `部品2`, `品番 3`. The doc
#: lane writes a multi-part sheet as English headings and a table, not as ①②③, so none of
#: the patterns above saw it.
#:
#: MEASURED 2026-09-12 on a customer sheet, a sheet carrying three different parts in three
#: thicknesses -- `Part 1: SS4.5 Laser Cut (4 pcs)`, `Part 2: SS2.3 Laser Cut (4 pcs)`,
#: `Part 3: SS2.3 Bent (2 pcs)`, said five times over between a table and the headings.
#: `_count_labeled_parts` answered 0, `multi_part_drawing` never fired, and one
#: a plate was modelled for the lot of them.
#:
#: The NUMBER is the identity, so the same part named in a table and again in a heading
#: counts once. A bare `part` with no number matches nothing, and one part alone is not a
#: multi-part sheet -- the gate that uses this asks for two.
_LABELED_PART_WORD = re.compile(
    r"(?:\bparts?|部品|品番|品目)\s*(?:No\.?|#)?\s*([1-9]\d?)\b",
    re.IGNORECASE,
)


#: A line that announces notes rather than parts. Whatever numbering it carries belongs
#: to the notes -- `注意事項`, `備考`, `Note(s)`, `Remarks`.
_NOTES_LINE = re.compile(
    r"(?m)^.*(?:\u6ce8\u610f\u4e8b\u9805|\u5099\u8003|\u6ce8\u8a18|\bnotes?\b|\bremarks?\b).*$",
    re.IGNORECASE,
)


#: A numbered line that names one of these is an item in a list of FEATURES or views, not
#: a part. MEASURED 2026-09-24 on 7a customer sheet: the doc lane listed the plate's
#: holes as `1. **Top-left hole**` / `2. **Bottom-left hole**` / `3. **Right hole**`, and
#: a single flat plate was called a three-part sheet (`multi_part_drawing`, hard).
#: Only words that name a feature ITEM: a part's own description may say how it is made
#: or shaped (`1. 77 ブラケット 曲げ 板金`, `1. Corner bracket`) and is still a part.
_FEATURE_LIST_LABEL = re.compile(
    r"hole|穴|slot|cutout|notch|thread|\btap\b|タップ|view|図|note|注|"
    # A POSITION: `1. Bottom-left: (65, 10)` lists where something is, not a part
    # (2026-09-25, 7a customer sheet: the same three holes, listed without the word).
    r"\(\s*-?\d+(?:\.\d+)?\s*,\s*-?\d+(?:\.\d+)?\s*\)",
    re.IGNORECASE,
)


def _count_labeled_parts(ocr_text: str) -> int:
    text = ocr_text or ""
    marks = {m for m in _LABELED_PART_LINE.findall(text) if not _FEATURE_LIST_LABEL.search(m)}
    marks |= {"part:" + n for n in _LABELED_PART_WORD.findall(text)}
    for m in _LABELED_PART_MARKDOWN.finditer(text):
        for g in m.groups():
            if g:
                marks.add(g)
    # Also count distinct circled numerals anywhere (①…⑩) when >=2 appear -- EXCEPT the
    # ones numbering a notes list, which is what a 注意事項 block is made of.
    #
    # MEASURED 2026-09-12 on the a flange, whose title block carries
    # `注意事項 | ① 角部はバリ取りの事` and an empty `②`. Two circled numerals, so a
    # single-part drawing was called multi-part and blocked -- and only sometimes, because
    # whether the doc lane transcribes both markers varies run to run, which is the worst
    # way for a gate to behave. A numeral on a line that announces notes is numbering a
    # note.
    circled = {
        n for line in _NOTES_LINE.sub(" ", text).splitlines()
        for n in re.findall(r"[①②③④⑤⑥⑦⑧⑨⑩]", line)
    }
    if len(circled) >= 2:
        marks |= circled
    return len(marks)


def _ir_has_sheet_bend(ir: SketchIR) -> bool:
    return any(op.kind == "sheet_bend" for op in ir.ops)


def _ir_has_formed_profile(ir: SketchIR) -> bool:
    return any(e.kind == "polygon" for e in ir.entities) and (
        _ir_has_sheet_bend(ir) or any(op.kind == "extrude" for op in ir.ops)
    )


#: An extrude this short over a polygon is the sheet's GAUGE, not a bar's length.
FLAT_BLANK_MAX_EXTRUDE_MM = 12.0


def _is_flat_polygon_blank(ir: SketchIR) -> bool:
    """A non-rectangular FLAT blank: a polygon extruded by a gauge, with no bend.

    "Polygon + extrude" was taken as proof of a formed part everywhere, which is true of a
    cross-section extruded along a bar's length and false of a notched blank, an OCR
    fallback's measured contour or a traced outline extruded by its thickness -- so
    `bend_geometry` never fired for a bent part whose outline came back as a flat polygon
    (audit 2026-09-24, F2). A formed model carries a `sheet_bend`, the bend repair's
    record, or an extrude as long as a bar.
    """
    if _ir_has_sheet_bend(ir):
        return False
    meta = ir.metadata if isinstance(ir.metadata, dict) else {}
    if meta.get("cad_j_bend_repair"):
        return False
    polygons = {e.id for e in ir.entities if e.kind == "polygon"}
    heights = [
        float(getattr(op, "height", 0) or 0) for op in ir.ops
        if op.kind == "extrude" and getattr(op, "op", "add") == "add"
        and getattr(op, "profile", None) in polygons
    ]
    return bool(heights) and all(0 < h <= FLAT_BLANK_MAX_EXTRUDE_MM for h in heights)


def _ir_is_flat_rect_solid(ir: SketchIR) -> bool:
    """True when the model is a simple flat plate extrusion (no polygon/revolve)."""
    if any(op.kind == "revolve" for op in ir.ops):
        return False
    if any(e.kind == "polygon" for e in ir.entities):
        return False
    return _ir_has_plate_extrude(ir) or _is_single_flat_plate(ir)


def _extent_already_satisfies(entity, axis: str, value) -> bool:
    """Whether ``entity``'s own bounding box already measures ``value`` on ``axis``.

    Only shapes that carry explicit points can answer -- a path or polygon fitted to a
    read extent. Anything else, or any missing number, answers no, so the check can only
    ever REMOVE a false report and never suppress a real one.
    """
    if entity is None or value is None:
        return False
    points = getattr(entity, "points", None)
    if not points and type(entity).__name__ == "PathEntity":
        # A PATH carries `start` + `segments`, never `points` -- so this answered "no"
        # for the very shape its own docstring names, and every `outline.w` on a fitted
        # path was reported unapplied. Flattening is what the rest of the kernel does to
        # ask a path its size (2026-09-12).
        from factory_kernel.paths import path_points

        try:
            points = path_points(entity, on_impossible="chord")
        except Exception:  # noqa: BLE001 — an unreadable path simply cannot answer
            points = None
    if not points or len(points) < 3:
        return False
    try:
        coords = [float(p[0] if axis == "w" else p[1]) for p in points]
        target = float(value)
    except (TypeError, ValueError, IndexError):
        return False
    if target <= 0:
        return False
    measured = max(coords) - min(coords)
    return abs(measured - target) <= max(TOL_MM, target * 0.01)


def described_holes_note(count: int) -> dict[str, str]:
    """The one wording for "these holes came from words, not from the ink".

    The positions are the DRAWING's -- they come off dimension chains that balance
    against the part's own side -- but nothing in the ink was measured to find them:
    `detect_circles` returns no candidates at all on the fax this was written for. That
    is a fact about the geometry the operator is quoting, so it is re-derived from the
    record every time rather than carried as text that a clarify rebuild can drop.
    """
    return {
        "code": "holes_placed_from_description",
        "message_en": (
            f"{count} hole(s) were placed from the drawing's written description and "
            "its dimension chains — no circle was measured in the drawing itself. "
            "Check the pattern against the sheet before cutting."
        ),
        "message_ja": (
            f"{count}個の穴は、図面の記述と寸法チェーンから配置しました。"
            "線画から実測した円はありません。"
            "加工前に図面と穴配置を照合してください。"
        ),
    }


def bend_dropped_note(dropped: list[Any]) -> dict[str, str]:
    """The one wording for "the sheet bends this part and the model does not form it".

    Forced by the emitter, which lets ONE solid be formed: two `sheet_bend` ops on a
    single IR is a typed refusal, and joining the pages of a multi-part fax produces
    exactly that. The part is still emitted, so the operator has something to check --
    and what they are checking depends on how it was kept: the folded cross-section
    extruded along its length (no bend radius, no relief), or a flat blank of a part the
    drawing folds. Each page's record says which (``kept_as``); a record without it is
    the older flat case.
    """
    items = [d for d in dropped if isinstance(d, dict) and d.get("page") is not None]
    flat = sorted({int(d["page"]) for d in items if d.get("kept_as", "flat_blank") != "formed_section"})
    formed = sorted({int(d["page"]) for d in items if d.get("kept_as") == "formed_section"})
    where = lambda pages: ", ".join(f"p{p}" for p in pages) or "?"  # noqa: E731
    en: list[str] = []
    ja: list[str] = []
    if formed:
        en.append(
            f"The part(s) on {where(formed)} are folded on the drawing and are shown here as their "
            "folded cross-section extruded along its length; the forming record (flat pattern, "
            "bend lines) stays with each page, because this document holds several parts."
        )
        ja.append(
            f"{where(formed)} の部品は曲げ加工品で、折れ断面を長さ方向に押し出した形で"
            "表示しています（展開図・曲げ線は各ページ単独の結果にあります）。"
        )
    if flat or not formed:
        en.append(
            f"The part(s) on {where(flat)} are FOLDED on the drawing and are shown here as flat "
            "blanks: only one formed solid can be built per model, and this document holds "
            "several parts."
        )
        ja.append(
            f"{where(flat)} の部品は図面では曲げ加工されていますが、ここでは展開（平板）で"
            "表示しています（1モデルに成形できるのは1部品のみのため）。"
        )
    en.append("Model those pages on their own before quoting the formed size.")
    ja.append("曲げ後の寸法は該当ページを単独で読み込んでご確認ください。")
    return {"code": "bend_dropped_on_join", "message_en": " ".join(en), "message_ja": "".join(ja)}


def outline_reseated_note(reseated: dict[str, Any]) -> dict[str, str]:
    """The one wording for "this outline was rebuilt to fit the size it states".

    The reader drew a boundary bigger than its own stated extent and the arcs were
    returned to the inside of it. That is the right correction and it is still a change
    to the part's shape, made because two readings contradicted each other -- so the
    operator is the one to confirm which end is which. It matters most for exactly the
    thing this cannot know: 596-260702-3147-BIN draws BOTH ends of its strip round and
    the reader reported one arc, so the modelled part has a square end the drawing does
    not. Nothing in the record says otherwise, and inventing the second cap would be
    guessing; saying so is not.
    """
    names = ", ".join(sorted(reseated))
    first = reseated[sorted(reseated)[0]] if reseated else {}
    was = first.get("was") or []
    stated = first.get("stated") or []
    span = f"{was[0]} x {was[1]}" if len(was) == 2 else "?"
    want = f"{stated[0]} x {stated[1]}" if len(stated) == 2 else "?"
    return {
        "code": "outline_reseated_note",
        "message_en": (
            f"The outline ({names}) was drawn {span} mm against its own stated "
            f"{want} mm, so its corner arcs were moved inside the stated size. "
            "Check the shape of BOTH ends before quoting."
        ),
        "message_ja": (
            f"外形（{names}）は記載寸法 {want} mm に対して {span} mm で作図されていたため、"
            "コーナーR を寸法内に収め直しました。"
            "見積前に両端の形状をご確認ください。"
        ),
    }


def measured_corner_radius_note(radii: dict[str, float]) -> dict[str, str]:
    """The one wording for "this radius was measured off the drawing, not read from it".

    A sheet often rounds a corner without dimensioning it -- 590-260625-9253-MH draws
    its top two round and states no `R` anywhere -- so the alternative to measuring is
    a square corner, which is the wrong part. But a measured number carries none of a
    callout's authority, and the operator has to be the one to decide it is right.
    """
    value = sum(radii.values()) / max(1, len(radii))
    where = ", ".join(sorted(radii))
    return {
        "code": "corner_radius_measured_note",
        "message_en": (
            f"R{value:.1f} on {len(radii)} corner(s) ({where}) was MEASURED from the "
            "drawn outline; the sheet states no radius. Confirm it before quoting."
        ),
        "message_ja": (
            f"コーナー{len(radii)}箇所の R{value:.1f} は図面の外形線から実測した値です。"
            "図面に半径の記載はありません。見積前にご確認ください。"
        ),
    }


def slot_length_note(stated: int) -> dict[str, str]:
    """The one wording for "these slots are round holes until their length is read",
    shared by the clarify stamp and the verifier so the operator reads it once."""
    return {
        "code": "slot_length_note",
        "message_en": (
            f"{stated} slot(s) (長穴) are modelled as round holes of their stated width; "
            "the slot length was not read. Confirm the slot length before quoting."
        ),
        "message_ja": (
            f"長穴 {stated} 箇所は記載の幅の丸穴として作成しています。"
            "長穴の長さは読み取れていません。見積前に長さを確認してください。"
        ),
    }


def _expected_feature_count(ocr_text: str) -> int:
    """Sum of multi-instance hole/feature callouts read from the drawing."""
    total = 0
    # The SAME callout reaches this text more than once — the doc lane writes a
    # structured section and then dumps the raw title block, so `2-Ø6` and `2-M5` each
    # appeared twice on RK01-00-002 and were counted twice (2026-09-11). A callout is a
    # statement about the part, not an occurrence in a string.
    seen: set[str] = set()
    for m in _MULTI_FEATURE_CALLOUT.finditer(ocr_text or ""):
        token = _callout_token(m.group(0))
        if token in seen:
            continue
        if _RADIUS_CALLOUT.fullmatch(m.group(0).strip()):
            continue  # a radius is a fillet; this gate counts holes
        seen.add(token)
        try:
            n = int(m.group(1))
        except (TypeError, ValueError):
            continue
        if 2 <= n <= 64:
            total += n
    # Slots count too. `_MULTI_FEATURE_CALLOUT` is anchored on φ/M/R, so a sheet whose
    # only features are 長穴 expected ZERO features and could never underfit — it shipped
    # `features: 0` and said nothing. MEASURED 2026-09-11 on
    # 162-260701-940-BIN-a customer sheet-162, which draws two obround slots and calls them
    # `長穴 (10×20)`.
    from factory_kernel.hole_pattern import parse_slot_callouts

    total += sum(s.count for s in parse_slot_callouts(ocr_text or ""))
    return total


#: Semantic feature types that ARE holes for the purpose of "did the model make the
#: holes the sheet calls out". The expected side counts `n-M<d>` threads and `長穴`
#: slots; the modelled side has to count the features those callouts become.
_HOLE_CLASS_FEATURE_TYPES = frozenset({
    "countersink", "counterbore", "csk", "cbore", "spotface", "tapped", "tap",
    "thread", "threaded_hole", "drill", "slot", "obround", "long_hole",
})


def _semantic_hole_count(f: Any) -> int:
    """How many holes a semantic feature stands for: its own ``count`` param, else the
    count printed in the callout it says it came from, else one."""
    params = getattr(f, "params", None) or {}
    try:
        n = int(params.get("count") or 0)
    except (TypeError, ValueError):
        n = 0
    if n >= 1:
        return n
    linked = getattr(f, "linked_ocr", None) or []
    if linked:
        from factory_kernel.hole_pattern import parse_counted_hole_callouts

        for text in linked:
            groups = parse_counted_hole_callouts(str(text))
            if groups:
                return max(1, int(groups[0].count))
    return 1


def _holes_over_callout(ir: SketchIR, ocr_text: str) -> list[tuple[float, int, int]]:
    """(size, stated count, modelled count) for each counted callout the model exceeds.

    Counts per SIZE, summed over every callout of that size, so two groups called out
    separately are not an overrun of either; a hole matches a size within 5 %.

    PER PAGE in a joined document: each page's holes (`pN_` ids) against that page's own
    text (`[page N]`). Across the whole join, identical callouts on different parts
    collapse into one and the stated count comes out low -- measured on a customer sheet, where
    `3-6.6キリ` recurs on several parts.
    """
    import re as _re

    from factory_kernel.cad_j_repair import _own_page_text
    from factory_kernel.hole_pattern import parse_counted_hole_callouts

    groups: dict[str, list[float]] = {}
    for f in ir.features:
        if getattr(f, "kind", None) != "hole":
            continue
        m = _re.match(r"^p(\d+)[a-z]?_", str(getattr(f, "id", "") or ""))
        groups.setdefault(m.group(1) if m else "", []).append(float(getattr(f, "diameter", 0) or 0))
    out = []
    for page, diams in sorted(groups.items()):
        text = _own_page_text(f"p{page}_x", ocr_text or "") if page else (ocr_text or "")
        stated: dict[float, int] = {}
        for c in parse_counted_hole_callouts(text):
            try:
                d, n = float(c.diameter), int(c.count)
            except (TypeError, ValueError):
                continue
            if d > 0 and n > 0:
                stated[round(d, 3)] = stated.get(round(d, 3), 0) + n
        # A callout whose `φ` the OCR dropped arrives as a bare `3-12`. MEASURED 2026-10-21
        # on a customer sheet: `3-M12` (three tapped holes) and `3-φ12長穴` (three slots)
        # reached this check as `3-M12 ... 3-12`, so the sheet stated three holes of 12 and the
        # model's six were reported as an overrun. A bare `n-D` counts ONLY when D is a size
        # the sheet already states with a proper callout -- that corroboration is what keeps a
        # date, a phone number or a page reference from becoming a hole.
        for d, n in _bare_callouts_of_stated_sizes(text, set(stated)).items():
            stated[d] = stated.get(d, 0) + n
        for d, n in sorted(stated.items()):
            got = sum(1 for x in diams if abs(x - d) <= 0.05 * d)
            if got > n:
                out.append((d, n, got))
    return out


_BARE_COUNTED = re.compile(r"(?<![\w.\-xX×:/])([1-9]\d?)\s*-\s*(\d{1,3}(?:\.\d+)?)(?![\w.\-])")


def _bare_callouts_of_stated_sizes(text: str, sizes: set[float]) -> dict[float, int]:
    """``{size: count}`` for bare ``n-D`` tokens whose D matches a size already stated.

    Whatever else the sheet says with that exact token is already counted, so a token that
    also appears as a proper callout (`3-φ12`, `3-M12`) is not counted twice.
    """
    if not sizes:
        return {}
    proper = {_callout_token(m.group(0)) for m in _MULTI_FEATURE_CALLOUT.finditer(text or "")}
    out: dict[float, int] = {}
    seen: set[str] = set()
    for m in _BARE_COUNTED.finditer(text or ""):
        try:
            n, d = int(m.group(1)), float(m.group(2))
        except ValueError:
            continue
        if not (2 <= n <= 64):
            continue
        match = next((s for s in sizes if abs(s - d) <= 0.05 * s), None)
        if match is None:
            continue
        token = f"{n}|{d:g}"
        if token in seen or any(t.replace("Ø", "") == token for t in proper):
            continue
        seen.add(token)
        out[match] = out.get(match, 0) + n
    return out


def _radius_exceeding_part(ir: SketchIR, ocr_text: str) -> tuple[float, float] | None:
    """(radius, part size) when the text states an R bigger than the whole model."""
    from factory_kernel.merge import parse_ocr_dimensions
    from factory_kernel.resolve import resolve

    radii = [d.value for d in parse_ocr_dimensions(ocr_text or "") if d.kind == "radius" and d.value >= 3.0]
    if not radii:
        return None
    try:
        resolved = resolve(ir)
    except Exception:  # noqa: BLE001 -- a check that cannot measure says nothing
        return None
    spans: list[float] = [max(r.width, r.height) for r in resolved.rects]
    spans += [c.diameter for c in resolved.circles]
    for shape in (*resolved.paths, *resolved.polygons):
        pts = list(getattr(shape, "points", []) or [])
        if len(pts) >= 3:
            spans.append(max(max(p[0] for p in pts) - min(p[0] for p in pts),
                             max(p[1] for p in pts) - min(p[1] for p in pts)))
    if not spans:
        return None
    part = max(spans)
    biggest = max(radii)
    return (biggest, round(part, 3)) if biggest > part else None


def _ir_feature_count(ir: SketchIR) -> int:
    # Hole-pattern gate counts HOLE features only. Concentric outline circles
    # (disk OD/ID) must not inflate the count vs OCR/CV bolt-hole callouts.
    holes = sum(1 for f in ir.features if getattr(f, "kind", None) == "hole")
    # A hole cut through a leg of a formed part (`ir.SideCut`) is still a hole the sheet called out.
    holes += sum(1 for c in getattr(ir, "side_cuts", None) or [] if getattr(c, "kind", None) == "hole")
    # ...and the hole-class SEMANTIC features. The vision lane models `2-M5用皿モミ` as
    # ONE countersink feature carrying `linked_ocr: ["2-M5用皿モミ"]`, not as two holes.
    # Counting holes alone read that sheet as "4 expected, 2 modelled" and blocked a
    # job whose every hole was present (RK01-00-002, 2026-09-11). A countersink is a
    # hole with a chamfer; the callout it names says how many.
    holes += sum(
        _semantic_hole_count(f)
        for f in ir.features
        if getattr(f, "kind", None) == "feature"
        and str(getattr(f, "feature_type", "") or "").strip().lower() in _HOLE_CLASS_FEATURE_TYPES
    )
    # Legacy plate sketches sometimes encode a lone hole as a circle entity
    # with no features[] — keep a soft floor so those don't false-underfit.
    if holes == 0:
        circles = sum(1 for e in ir.entities if e.kind == "circle")
        return min(circles, 1)
    return holes


#: A hole smaller than this fraction of the sheet's own thickness cannot be made in it.
#: Punching wants the diameter to be at least the thickness; even drilling or laser in
#: sheet rarely goes below about a third of it. MEASURED 2026-09-13 across the ten-drawing
#: corpus, as the smallest hole over the sheet gauge: a customer sheet 2.00, RK01 2.00, a customer sheet
#: 2.40, a customer sheet 0.625 -- and a phantom read of 4117-NGN at 0.053. Everything a person
#: drew sits at 0.6 and above; the gap to the phantom is twelve-fold, so this sits far
#: below any real part and still three times clear of the smallest real one.
HOLE_MIN_THICKNESS_FRAC = float(os.environ.get("FACTORY_HOLE_MIN_T_FRAC", "0.2") or 0.2)


def _unmakeable_holes(ir: SketchIR) -> list[tuple[str, float, float]]:
    """Holes too small to exist in this material: ``(id, diameter, thickness)``.

    MEASURED 2026-09-13 on 4117-260702-1322-NGN. A contour read of that sheet returned a
    8.4 mm disk carrying four 0.32 mm holes, against a sheet stating 6 mm plate -- a
    19:1 depth-to-diameter ratio, which is not a hole, it is a scale error. It verified
    CLEAN, and `_pipeline_a_outverifies` hands the part to whichever reading does, so a
    correct a plate with eight holes was replaced by a washer.

    Reported on the geometry itself rather than on the lane that proposed it: a hole
    that cannot be made is not made better by having come from anywhere in particular.
    """
    meta = ir.metadata if isinstance(ir.metadata, dict) else {}
    # THE MATERIAL A HOLE IS CUT IN IS THE BODY IT SITS IN. A formed part's extrude is its LENGTH (the section holds the
    # gauge), and a joined document holds parts of different gauges: MEASURED 2026-11-26 on 4586-HT, once its channel
    # was formed, the first extrude (150, the channel's length) was taken as the material of the OTHER plate's Ø10
    # hole -- "far smaller than the 150 mm material" -- a hard error on a correct part.
    bodies = _flat_bodies(ir)
    thickness = 0.0
    if len(bodies) <= 1:
        for key in ("sheet_thickness_mm", "thickness"):
            try:
                thickness = float(meta.get(key) or 0.0)
            except (TypeError, ValueError):
                thickness = 0.0
            if thickness > 0:
                break
        if thickness <= 0 and bodies:
            thickness = bodies[0][1]
    out: list[tuple[str, float, float]] = []
    for f in ir.features or []:
        if getattr(f, "kind", None) != "hole":
            continue
        try:
            dia = float(getattr(f, "diameter", 0.0) or 0.0)
            cx, cy = (float(v) for v in list(getattr(f, "center", None) or [])[:2])
        except (TypeError, ValueError):
            continue
        t = thickness
        if len(bodies) > 1:
            t = next((h for box, h in bodies if box[0] <= cx <= box[2] and box[1] <= cy <= box[3]), 0.0)
        if t > 0 and 0 < dia < HOLE_MIN_THICKNESS_FRAC * t:
            out.append((str(getattr(f, "id", "") or "?"), dia, t))
    return out


def _flat_bodies(ir: SketchIR) -> list[tuple[tuple[float, float, float, float], float]]:
    """``[(bbox, thickness)]`` of every FLAT body an add extrude builds (rect, circle or path outline); a formed
    section's extrude (a polygon profile) is its length, not a gauge, and is left out."""
    shapes: dict[str, tuple[float, float, float, float]] = {}
    for e in ir.entities or []:
        kind = type(e).__name__
        try:
            if kind == "RectEntity":
                x, y = (float(v) for v in e.corner)
                shapes[str(e.id)] = (x, y, x + float(e.width), y + float(e.height))
            elif kind == "CircleEntity":
                cx, cy = (float(v) for v in e.center)
                r = float(e.radius) if getattr(e, "radius", None) else float(getattr(e, "diameter", 0) or 0) / 2.0
                shapes[str(e.id)] = (cx - r, cy - r, cx + r, cy + r)
            elif kind == "PathEntity":
                pts = [list(e.start)] + [list(getattr(s, "to", None) or []) for s in (e.segments or [])]
                xs, ys = [float(p[0]) for p in pts if len(p) >= 2], [float(p[1]) for p in pts if len(p) >= 2]
                if xs and ys:
                    shapes[str(e.id)] = (min(xs), min(ys), max(xs), max(ys))
        except (TypeError, ValueError, AttributeError):
            continue
    out = []
    for op in ir.ops or []:
        if getattr(op, "kind", None) != "extrude" or getattr(op, "op", "add") != "add":
            continue
        box = shapes.get(str(getattr(op, "profile", "") or ""))
        try:
            h = float(getattr(op, "height", 0.0) or 0.0)
        except (TypeError, ValueError):
            continue
        if box is not None and h > 0:
            out.append((box, h))
    return out


def _dimensioned_but_unmodelled(ir: SketchIR) -> int:
    """Dimensions whose target names no entity or feature — features the reader SAW and
    did not place.

    MEASURED (complex_drawing_1, 2026-09-05): the model returned the plate exactly
    (495 x 660 x 6, all three matching) and nine linear dimensions targeting ``h1``..``h9``
    with **no features at all**. Nine holes dimensioned, none created.

    Before this, that arrived as ``dimension_mismatch`` — "N dimension(s) do not match
    resolved geometry" — which reads as *our numbers disagree* when the truth is *the
    reader skipped the holes*. It is the same evidence the OCR callout counter and the CV
    circle counter already supply, from a third source: the reader's own dimensions.
    """
    from factory_kernel.resolve import names_the_sheet

    known = {str(getattr(e, "id", "")) for e in ir.entities}
    known |= {str(getattr(f, "id", "")) for f in ir.features}
    known.discard("")
    # COUNTED ONCE PER FEATURE, NOT ONCE PER DIMENSION. A reader that measures the same
    # hole twice has still seen one hole: MEASURED 2026-09-15 on 225-260702-100-KS, which
    # returns `linear 180 -> h1` AND `radius 9 -> h1` for the same bore, so a sheet whose
    # reader saw four holes was reported as "~5 holes called out". The number goes
    # straight into `feature_count_underfit`, which the operator reads as the count the
    # drawing states -- and into the repair gate, which then looks for a hole that is not
    # there.
    seen: set[str] = set()
    for d in ir.dimensions:
        target = str(getattr(d, "target", "") or "").strip()
        if not target:
            continue
        # A TARGET THAT NAMES THE SHEET NAMES NO FEATURE, and never will. A drawing
        # states its thickness against `thickness` / `t` / `*.t`, `resolve` applies it
        # from there, and nothing carries that id -- so counting it as a hole the reader
        # saw and skipped is reading evidence that was never there. MEASURED 2026-09-13:
        # true of 8 of the 10 corpus drawings, and on 596-260702-3147-BIN it was the
        # difference that pushed 3 modelled features against "~5 expected".
        if names_the_sheet(target):
            continue
        # One dimension may name SEVERAL features -- a pitch between two holes reaches
        # here as `h1,h2` (225-260702-100-KS). Both exist; the joined string does not,
        # and counting it as a missing feature is the same mistake.
        roots = [part.split(".", 1)[0].strip() for part in target.split(",")]
        roots = [r for r in roots if r]
        if roots and all(r in known for r in roots):
            continue
        # Only the ones that are MISSING. A pitch naming one modelled hole and one that
        # is not (`h1,h9`) is evidence of exactly one feature the reader did not place.
        seen.update(r for r in roots if r not in known)
    return len(seen)


def _cv_circle_count(ir: SketchIR) -> int:
    """Deterministic circle count stamped by the pipeline (0 when detection off/absent).

    Comparable to _ir_feature_count: both count holes + circle entities, and the CV
    detector likewise counts an outer profile ring as one circle — so a correct disk
    (outer + hole) reads 2 on both sides and never trips the underfit gate.
    """
    meta = ir.metadata if isinstance(ir.metadata, dict) else {}
    try:
        return int(meta.get("cv_circle_count") or 0)
    except (TypeError, ValueError):
        return 0


def _feature_realized(f: Any) -> bool:
    """Whether the emitter turned this semantic feature into geometry. Single
    source of truth: resolve._semantic_feature_realized (used by the emitters)."""
    from factory_kernel.resolve import _semantic_feature_realized

    ftype = (getattr(f, "feature_type", "") or "").strip().lower()
    center = getattr(f, "center", None)
    has_center = isinstance(center, list) and len(center) >= 2
    params = getattr(f, "params", {}) or {}
    return _semantic_feature_realized(ftype, params, has_center)


def build_shaft_ir_from_ocr(ocr_text: str, *, units: str = "mm") -> dict[str, Any] | None:
    """Build a stepped shaft revolve IR from OCR diameter/length labels."""
    dims = parse_ocr_dimensions(ocr_text)
    diameters = sorted({d.value for d in dims if d.kind == "diameter"}, reverse=True)
    linears = sorted({d.value for d in dims if d.kind == "linear"}, reverse=True)
    if len(diameters) < 2 or not linears:
        return None

    length = linears[0]
    d_outer, d_inner = diameters[0], diameters[1]
    split = length * 0.55
    r0, r1 = d_outer / 2, d_inner / 2
    points = [
        [0.0, 0.0],
        [r0, 0.0],
        [r0, split],
        [r1, split],
        [r1, length],
        [0.0, length],
    ]
    return {
        "units": units,
        "view": "side",
        "entities": [{"kind": "polygon", "id": "shaft_profile", "points": points}],
        "dimensions": [
            {"type": "diameter", "id": "d_outer", "value": d_outer, "target": "shaft_profile"},
            {"type": "diameter", "id": "d_inner", "value": d_inner, "target": "shaft_profile"},
            {"type": "linear", "id": "length", "value": length, "target": "shaft_profile"},
        ],
        "features": [],
        "ops": [{"kind": "revolve", "profile": "shaft_profile", "angle": 360}],
        "clarify": [],
        "metadata": {
            "shaft_from_ocr": True,
            "hybrid": True,
            "synthetic_step_split": True,
            "fabricated_dimensions": ["shaft_step_split"],
        },
    }


def verify_sketch_ir(
    ir: SketchIR,
    *,
    ocr_text: str = "",
    vision_degraded: bool = False,
    operator_confirmed: bool = False,
    reprojection: "ReprojectionReport | None" = None,
) -> VerifyReport:
    """Run deterministic gates; fail-closed on topology mismatch.

    ``operator_confirmed`` records that a human reviewed the extracted fields; it
    never authorizes missing geometry. Quote-critical topology, feature, degraded
    vision, and ambiguity gates remain hard errors.

    ``reprojection`` (§6) is the visual closure: the solid rendered back into the views
    it came from and compared with the drawing. It is a HARD error when it fails, and
    ``operator_confirmed`` does not soften it — a human confirming the numbers is not a
    human confirming the SHAPE, and the whole reason this gate exists is that a
    wrong-but-plausible solid has numbers that agree.
    """
    issues: list[VerifyIssue] = []
    family = infer_part_family(ocr_text, ir)
    hard = "error"

    parsed = parse_sketch_ir(ir.model_dump() if isinstance(ir, SketchIR) else ir)
    if not parsed.ir:
        issues.append(
            VerifyIssue(
                code="invalid_ir",
                message_en="SketchIR failed validation.",
                message_ja="SketchIRの検証に失敗しました。",
            )
        )
        return VerifyReport(ok=False, part_family=family, issues=issues, score=0.0)

    working = parsed.ir

    # An arc the reader mis-sized — radius 5 across a 40 mm chord — describes no circle.
    # `path_points` refuses it rather than growing it into a fillet the drawing never
    # called for, and that refusal is correct. What was wrong is that it arrived
    # UNCAUGHT: measured 2026-09-09 on easy_drawing_1, PathGeometryError escaped
    # `build_tolerance_report` below and killed the job with status=failed and an EMPTY
    # clarify list, so the operator was told nothing at all about a drawing the pipeline
    # had otherwise read to `dimension_assignment`.
    #
    # Ask before anything resolves, because every emitter calls `resolve()` too: this is
    # not one crash site but eight, and catching it at the tolerance call alone would
    # only move the traceback from verify to emit.
    #
    # It lands with `invalid_ir` in NO_GEOMETRY_CODES rather than riding along as an
    # always-emit worklist item, and that is deliberate: `resolve()` cannot flatten this
    # path at all, so there is no best-estimate solid to hand over — the same answer
    # `emit_failed` gives, reached before the emitter is asked.
    path_problems: list[tuple[str, str]] = []
    for ent in working.entities:
        if not isinstance(ent, PathEntity):
            continue
        problem = path_geometry_problem(ent)
        if problem:
            path_problems.append((str(ent.id), problem))
    if path_problems:
        detail = "; ".join(f"{eid}: {msg}" for eid, msg in path_problems)
        issues.append(
            VerifyIssue(
                code="path_geometry_invalid",
                message_en=(
                    f"A path describes a curve that cannot exist ({detail}), so no solid "
                    "can be built from it. Check the arc radius against the drawing."
                ),
                message_ja=(
                    f"成立しない円弧のため形状を生成できません（{detail}）。"
                    "図面と円弧半径を照合してください。"
                ),
                severity=hard,
            )
        )
        return VerifyReport(ok=False, part_family=family, issues=issues, score=0.0)

    # A dimension whose target does not exist is EVIDENCE BEING THROWN AWAY.
    #
    # `resolve` looks its target up in the entity map, finds nothing, and `continue`s. That
    # is the right thing for resolve to do — it cannot place a number on a shape that is not
    # there — but nobody ever said so, and the number was read off the drawing.
    #
    # MEASURED 2026-09-10, 3d_1.png: dimensions `plate1.w = 1830` and `plate1.h = 500`
    # against entities that are two CIRCLES, `disk` and `inner`, at Ø9710 and Ø9640 — pixel
    # coordinates escaping as millimetres. The reader had read a plate and then modelled a
    # nine-metre disk, and both halves of that contradiction were on the IR at once. The
    # job shipped `status: ready` with the plate dimensions silently dropped.
    #
    # This does not block the build — always-emit still hands over the best model there is —
    # but it is quote-critical: numbers the drawing states are not in the solid, so the part
    # may not be the shape that was ordered.
    # Restricted to `<id>.w` / `<id>.h` — the EXTENTS of a profile — and calibrated against
    # the corpus rather than guessed. Measured over all 13 fixtures 2026-09-10, the broad
    # version fired on 9 of them including complex_drawing_1, which PASSES; orphan ratios ran
    # 0.94 (3d_1) down through 0.80, 0.69 with no threshold separating a broken read from a
    # working one. The reason is that orphaned HOLE targets — h1, h2, h1.center_x — are
    # ordinary here: the reader routinely measures holes the feature lane does not realize,
    # and `feature_count_underfit` already says so. Repeating it as a second hard code makes
    # both worthless.
    #
    # An outline is different. `plate1.w` on a model whose only entities are circles is the
    # reader having measured one shape and built another, which is 3d_1 exactly.
    known_ids = {str(e.id) for e in working.entities} | {str(f.id) for f in working.features}
    orphaned: list[tuple[str, str]] = []
    for dim in working.dimensions or []:
        target = str(getattr(dim, "target", "") or "")
        low = target.lower()
        if not low.endswith(".w") and not low.endswith(".h"):
            continue
        eid = target.split(".", 1)[0]
        if eid and eid not in known_ids:
            orphaned.append((str(getattr(dim, "id", "") or "?"), target))
    # A target that EXISTS but is the wrong KIND is dropped just as quietly.
    #
    # `resolve` applies `<id>.w` / `<id>.h` only to a RectEntity; every other kind hits a
    # `continue`. MEASURED 2026-09-10, and it is exactly the two fixtures still failing:
    # 3d_4_1 carries `profile.w = 70` and `profile.h = 150` — its sheet says 70 x 150 —
    # against a PATH, and easy_drawing_1 carries `outline.w = 80` against a path on a sheet
    # that is 80 x 80. Both numbers were read correctly and both were thrown away.
    #
    # Reported, NOT applied. Scaling the path to fit would deform it: 3d_4_1's profile
    # holds an R15 arc, and taking its height from 15 to 150 turns that circle into an
    # ellipse SketchIR cannot represent. A part quietly deformed to satisfy a number is
    # worse than a part that says the number did not fit.
    # A rectangular CUTOUT is a rectangle too -- `inner.w` / `inner.h` are its edges and
    # `resolve` applies them. Without this a 50 x 50 sketch with a 21.2 window cut exactly
    # where it was drawn reported "inner.w on a ?, inner.h on a ? ... not applied"
    # (MEASURED 2026-09-11).
    _rect_ids = {str(e.id) for e in working.entities
                 if type(e).__name__ == "RectEntity"} | {
        str(f.id) for f in working.features
        if type(f).__name__ == "RectCutoutFeature"}
    mismatched: list[tuple[str, str]] = []
    for dim in working.dimensions or []:
        target = str(getattr(dim, "target", "") or "")
        low = target.lower()
        if not low.endswith(".w") and not low.endswith(".h"):
            continue
        eid = target.split(".", 1)[0]
        if eid and eid in known_ids and eid not in _rect_ids:
            entity = next((e for e in working.entities if str(e.id) == eid), None)
            # ...UNLESS THE SHAPE ALREADY MEASURES IT. A measured profile is fitted onto
            # the extent that was read, so `plate.w = 38` on that polygon is not a number
            # thrown away -- it is the number the polygon was built from. `resolve` still
            # cannot APPLY it (scaling a path would deform its arcs, which is why it does
            # not try), but reporting it as unapplied told the operator of a correct
            # profile to go and check a shape that already matched (MEASURED 2026-09-11
            # on the HX blank). What is reported is disagreement, not inapplicability.
            if _extent_already_satisfies(entity, low[-1], getattr(dim, "value", None)):
                continue
            kind = type(entity).__name__ if entity is not None else "?"
            mismatched.append((target, kind))
    if mismatched:
        shown = ", ".join(f"{t} on a {k}" for t, k in mismatched[:4])
        issues.append(
            VerifyIssue(
                code="dimension_target_not_a_rect",
                message_en=(
                    f"{len(mismatched)} outline dimension(s) name a shape that is not a "
                    f"rectangle ({shown}), so they were not applied. The numbers were read "
                    "off the drawing — check the profile is the shape it should be."
                ),
                message_ja=(
                    f"{len(mismatched)} 件の外形寸法が矩形以外の"
                    f"形状を指しており（{shown}）、"
                    "適用されていません。"
                    "図面から読み取った値のため、"
                    "輪郭形状をご確認ください。"
                ),
                severity=hard,
            )
        )

    if orphaned:
        shown = ", ".join(f"{t} ({i})" for i, t in orphaned[:6])
        more = f" and {len(orphaned) - 6} more" if len(orphaned) > 6 else ""
        issues.append(
            VerifyIssue(
                code="dimension_target_missing",
                message_en=(
                    f"{len(orphaned)} dimension(s) name a shape this model does not contain "
                    f"— {shown}{more}. Those numbers were read off the drawing and are not in "
                    "the solid, so check the part is the shape the drawing shows."
                ),
                message_ja=(
                    f"{len(orphaned)} 件の寸法が、このモデルに存在しない"
                    f"形状を指しています （{shown}{more}）。"
                    "図面から読み取った値が形状に反映されていないため、"
                    "形状が図面どおりか確認してください。"
                ),
                severity=hard,
            )
        )

    fabricated = working.metadata.get("fabricated_dimensions") if isinstance(working.metadata, dict) else None
    if fabricated:
        issues.append(
            VerifyIssue(
                code="synthetic_dimension",
                message_en=f"Model contains estimated dimensions without drawing evidence: {', '.join(map(str, fabricated))}.",
                message_ja=f"図面根拠のない推定寸法があります: {', '.join(map(str, fabricated))}。",
                severity=hard,
            )
        )

    if family == "shaft" and _ir_has_plate_extrude(working) and not _ir_has_revolve(working):
        issues.append(
            VerifyIssue(
                code="topology_mismatch",
                message_en="Drawing looks like a shaft but model is a flat plate — use revolve + polygon profile.",
                message_ja="図面は軸部品ですがモデルが平板です。回転体（revolve）+ ポリゴンプロファイルが必要です。",
                severity=hard,
            )
        )

    # A TURNED SOLID ON A SHEET THAT SAYS IT IS BENT. A VLM revolve makes the family
    # `shaft` above, so the only topology gate (shaft-with-plate-extrude) could never fire
    # on a model that revolved a plate, and every plate guard skips a revolve (audit
    # 2026-09-24, F1). Plate words are NOT the test -- フランジ, 板厚 and `t=` appear on
    # real flanges, which are revolved correctly -- but a formed sheet part, one the text
    # says is bent, cannot be a solid of revolution.
    if _ir_has_revolve(working) and ocr_text:
        from factory_kernel.cad_j_repair import bend_evidence as _bend_evidence

        if _bend_evidence(ocr_text):
            issues.append(
                VerifyIssue(
                    code="topology_mismatch",
                    message_en="The drawing describes a bent sheet part, but the model is a "
                               "revolved (turned) solid. Rebuild it as a sheet profile.",
                    message_ja="図面は曲げ板金部品ですが、モデルは回転体です。"
                               "板金プロファイルとして作り直してください。",
                    severity=hard,
                )
            )

    _unmakeable = _unmakeable_holes(working)
    if _unmakeable:
        shown = ", ".join(f"{i} Ø{d:.2f}" for i, d, _ in _unmakeable[:4])
        _t = _unmakeable[0][2]
        issues.append(
            VerifyIssue(
                code="hole_smaller_than_material",
                message_en=(
                    f"{len(_unmakeable)} hole(s) ({shown}) are far smaller than the "
                    f"{_t:g} mm material they are cut in, which no sheet process makes. "
                    "The scale of the reading is wrong, not the holes."
                ),
                message_ja=(
                    f"{len(_unmakeable)} 箇所の穴（{shown}）が板厚 {_t:g} mm に対して"
                    "小さすぎ、板金加工では製作できません。"
                    "穴ではなく読み取りの縮尺が誤っている可能性があります。"
                ),
                severity=hard,
            )
        )

    ocr_dims = parse_ocr_dimensions(ocr_text)
    if len(ocr_dims) >= 5 and len(working.dimensions) < 2:
        issues.append(
            VerifyIssue(
                code="ocr_underfit",
                message_en="OCR found many dimensions but the model captured too few.",
                message_ja="OCRで多くの寸法を検出しましたが、モデルに反映されていません。",
                severity=hard,
            )
        )

    # Hole-pattern underfit: the drawing calls out / shows N holes but the model
    # reproduced far fewer. A single ø11 disk standing in for a 6-hole plate is
    # exactly this failure — block it rather than ship the wrong part. "Expected"
    # is the max of two independent, deterministic signals: OCR multi-hole
    # callouts ("4-ø7") and the deterministic CV circle count (which catches
    # patterns OCR never spells out). The single +1 slack absorbs CV's ~±1
    # taxonomy noise (an outer profile ring), so this stays quiet on correct
    # drawings — measured 0/72 false alarms on the clean corpus.
    ocr_expected = _expected_feature_count(ocr_text)
    cv_expected = _cv_circle_count(working)
    # A dimension pointing at a feature that was never created is the reader telling us it
    # saw one. Counted with the other two sources so the refusal names the real reason.
    unmodelled = _dimensioned_but_unmodelled(working)
    actual_features = _ir_feature_count(working)
    expected_features = max(ocr_expected, cv_expected, actual_features + unmodelled)
    if expected_features >= 2 and actual_features + 1 < expected_features:
        issues.append(
            VerifyIssue(
                code="feature_count_underfit",
                message_en=(
                    f"Drawing calls out ~{expected_features} holes/features but only "
                    f"{actual_features} were modeled. Trace the hole pattern before generating."
                ),
                message_ja=(
                    f"図面には約{expected_features}個の穴/特徴の指示がありますが、モデルは"
                    f"{actual_features}個のみです。穴配置をトレースしてから生成してください。"
                ),
                severity=hard,
            )
        )

    # MORE HOLES OF A SIZE THAN THE CALLOUT STATES. The counters above only ever ask
    # whether the model has too FEW. MEASURED 2026-09-25 on 250-260625-969-BIN (full
    # sweep): `2-φ6` on a plate whose central φ34.5 the reader missed; the CV lane found
    # the two φ6 plus two rings on the bore's rim, snapped all four to φ6, and the job went
    # quote_ready at 1.0 with four φ6 holes and no bore.
    for size, stated_n, modelled_n in _holes_over_callout(working, ocr_text):
        issues.append(
            VerifyIssue(
                code="hole_count_exceeds_callout",
                message_en=(
                    f"The drawing calls out {stated_n} hole(s) of φ{size:g}, but the model has "
                    f"{modelled_n}. The extra ones are not on the drawing — check every hole "
                    "of that size, and look for a feature the model missed."
                ),
                message_ja=(
                    f"図面のφ{size:g}の穴指示は{stated_n}個ですが、モデルには{modelled_n}個あります。"
                    "余分な穴は図面にありません。見落とした形状がないか確認してください。"
                ),
                severity=hard,
            )
        )

    # A RADIUS LARGER THAN THE WHOLE PART IS NOT ON THIS PART. MEASURED 2026-09-25 on
    # 432-260624-3030-HX (full sweep, second pass): a 90-wide SS400 16t blank with an R30
    # top and a φ25 hole was read as a φ25 x 16 disk -- the hole, as the part -- and went
    # quote_ready, because nothing the model had disagreed with the one number it kept.
    too_big = _radius_exceeding_part(working, ocr_text)
    if too_big:
        issues.append(
            VerifyIssue(
                code="radius_exceeds_part",
                message_en=(
                    f"The drawing states R{too_big[0]:g}, larger than the whole modelled part "
                    f"({too_big[1]:g} mm across). The model is not the part drawn — check the "
                    "outline before generating."
                ),
                message_ja=(
                    f"図面のR{too_big[0]:g}が、モデル全体の大きさ（{too_big[1]:g} mm）より大きい"
                    "ため、図面の部品と一致しません。生成前に外形を確認してください。"
                ),
                severity=hard,
            )
        )

    # A PATTERN STATED IN WORDS IS STILL STATED. Every counter above is anchored on
    # φ / M / R / 長穴, so a drawing the doc lane could only DESCRIBE -- `12 holes
    # arranged in a rectangular perimeter pattern` -- expects nothing and can therefore
    # never underfit. MEASURED 2026-09-14 on 452-260702-100-KS-452: page 1 is described
    # as twelve holes and six holes across its two plates, the VLM emitted no hole
    # features at all, a pitch repair placed two, and the job shipped `errors: none`.
    # The operator was told nothing.
    #
    # SOFT, and deliberately kept out of `_expected_feature_count`: that counter feeds
    # `constraint_graph._repair_hole_count`, which lays holes out in a ROW until it
    # reaches the number it is handed (twelve invented on an a flange,
    # 2026-09-12). A count carries no positions, so it is something to TELL the operator
    # rather than something to cut.
    if not any(i.code == "feature_count_underfit" for i in issues):
        from factory_kernel.hole_pattern import stated_hole_count_in_words

        worded = stated_hole_count_in_words(ocr_text)
        if worded is not None and actual_features + 1 < worded[0]:
            issues.append(
                VerifyIssue(
                    code="holes_described_not_placed",
                    message_en=(
                        f"The drawing describes ~{worded[0]} holes in words "
                        f"(“{worded[1]}”) but only {actual_features} could be "
                        "placed — no callout gives their size or position. Check the "
                        "hole pattern against the sheet before quoting."
                    ),
                    message_ja=(
                        f"図面は文章で約{worded[0]}個の穴を記載していますが"
                        f"（「{worded[1]}」）、配置できたのは{actual_features}個のみです。"
                        "寸法・位置の指示がないため、見積前に穴配置を図面と照合してください。"
                    ),
                    severity="warn",
                )
            )

    # THE COUNT IS READ, THE PLACES ARE NOT. When a sheet calls out two different
    # holes, the row that holds them is laid out rather than measured -- no pitch on the
    # drawing describes a mixed row -- so the model now carries every hole the drawing
    # asks for but not, necessarily, where it asks for them. Before this the second
    # callout was simply dropped and the operator saw `feature_count_underfit`, which at
    # least drew their eye to the holes. Getting the count right must not quietly remove
    # the only thing that said the positions need checking (MEASURED 2026-09-11).
    meta_for_holes = working.metadata if isinstance(working.metadata, dict) else {}
    if meta_for_holes.get("holes_placed_from") == "callout_layout":
        issues.append(
            VerifyIssue(
                code="hole_position",
                message_en=(
                    "Hole counts and sizes were read from the callouts, but their "
                    "positions were laid out, not measured from the drawing. Check every "
                    "hole position before generating."
                ),
                message_ja=(
                    "穴の数と径は指示から読み取りましたが、位置は図面から測定したものでは"
                    "なく仮配置です。生成前にすべての穴位置を確認してください。"
                ),
                severity="warn",
            )
        )

    tol_rows = build_tolerance_report(working)
    # Conflicting OCR labels on the same target (φ100 vs φ90 → outer) are review
    # noise once one value is bound onto geometry — keep only the closest match.
    matched_targets = {
        str(r.get("target") or "").lower()
        for r in tol_rows
        if r.get("ok") and str(r.get("target") or "").strip()
    }
    best_by_target: dict[str, dict] = {}
    for row in tol_rows:
        if row.get("ok"):
            continue
        target = str(row.get("target") or "").lower()
        if not target:
            continue
        prev = best_by_target.get(target)
        if prev is None:
            best_by_target[target] = row
            continue
        prev_delta = abs(float(prev.get("delta") or 1e9))
        row_delta = abs(float(row.get("delta") or 1e9))
        if row_delta < prev_delta:
            best_by_target[target] = row
    keep_ids = {str(r.get("id")) for r in best_by_target.values()}
    conflicting_ids = {
        str(r.get("id"))
        for r in tol_rows
        if (not r.get("ok"))
        and (
            str(r.get("target") or "").lower() in matched_targets
            or (
                str(r.get("target") or "").lower() in best_by_target
                and str(r.get("id")) not in keep_ids
            )
        )
    }

    def _hard_dim_row(row: dict) -> bool:
        if row.get("ok"):
            return False
        if row.get("note") in ("non_geometry", "extrude"):
            return False
        # A degraded run suppresses `ok` for every row, matching or not. Only a row that
        # actually DISAGREES is a mismatch; one that agrees is merely unverified, and
        # the run already carries `vision_degraded` to say so.
        if row.get("note") == "vision_degraded" and row.get("matched"):
            return False
        if row.get("id") == "extrude_height":
            return False
        if str(row.get("id") or "") in conflicting_ids:
            return False
        target = str(row.get("target") or "").lower()
        if not target.strip():
            # A PARKED READING NAMES NOTHING (`*_superseded`: the chain cross-check and the chain lanes clear its
            # target once the geometry it described is settled another way). There is nothing for it to disagree
            # with. MEASURED 2026-11-26 on normaldrawing_2 ①: its nine parked hole dimensions read as "9 dimension(s)
            # do not match resolved geometry" on a plate whose every hole and corner was placed by its chains.
            return False
        # Conflicting OCR thickness pairs (0.25 vs 0.5) are review noise once a
        # sheet gauge is bound onto extrude — don't hard-block Generate on them.
        if (
            "thickness" in target
            or target in ("t", "depth", "extrude", "height")
            or target.endswith(".t")
        ):
            return False
        # A DIMENSION NAMING NO SHAPE IS A MISSING FEATURE, NOT A WRONG NUMBER, and
        # `_dimensioned_but_unmodelled` already reports it as one -- that function's own
        # docstring says this arriving as "N dimension(s) do not match resolved
        # geometry" reads as *our numbers disagree* when the truth is *the reader
        # skipped a hole*. Counting it in both places states the fact twice and gates on
        # the wrong one: the feature gate deliberately allows one unplaced feature of
        # slack, which a hard mismatch here silently overrode. MEASURED 2026-09-13 on
        # 596-260702-3147-BIN, where `y4 -> h4` is the last gap of a 4.5/10.5/10.5/4.5
        # chain that runs to the EDGE, mislabelled as a fourth hole.
        roots = [part.split(".", 1)[0].strip() for part in target.split(",")]
        if roots and not all(r in known_ids for r in roots if r):
            return False
        return True

    bad_tol = [r for r in tol_rows if _hard_dim_row(r)]
    if bad_tol:
        # Formed profiles can carry dimensions from several orthographic views.
        # Disk/flange OCR also often double-labels OD/ID (φ100 + φ90 → outer);
        # once bolt repair / CV topology landed, keep this advisory only.
        meta = working.metadata if isinstance(working.metadata, dict) else {}
        # Prefer the repair stamps over family inference — JA OCR often leaves
        # family=unknown while still placing a full PCD bolt set.
        disk_ocr_noise = bool(
            meta.get("ocr_bolt_repair")
            or meta.get("cv_role") == "ocr_pcd_bolts"
            or family in ("disk", "flange")
        )
        # THE DISK EXEMPTION IS FOR DIAMETERS. A double-labelled OD/ID is noise on a
        # disk; the stated WIDTH of a flat outline disagreeing with the outline by more
        # than a tenth is not. MEASURED 2026-09-25 on 432-260624-3030-HX: `R30` and `φ25`
        # made the family "disk", and a 90-wide part traced 52.6 wide -- its Ø25 hole
        # left uncut because it fell on the traced edge -- went quote_ready on a warning.
        outline_off = any(
            str(r.get("target") or "").endswith((".w", ".h"))
            and float(r.get("requested") or 0) > 0
            and float(r.get("delta") or 0) > 0.10 * float(r.get("requested") or 0)
            for r in bad_tol
        )
        dim_sev = (
            "warn"
            if (
                _ir_has_sheet_bend(working)
                or _ir_has_formed_profile(working)
                or (disk_ocr_noise and not outline_off)
            )
            else hard
        )
        issues.append(
            VerifyIssue(
                code="dimension_mismatch",
                message_en=f"{len(bad_tol)} dimension(s) do not match resolved geometry.",
                message_ja=f"{len(bad_tol)} 件の寸法が幾何と一致しません。",
                severity=dim_sev,
            )
        )

    try:
        scad = emit_openscad(working)
        if len(scad.strip()) < 40:
            issues.append(
                VerifyIssue(
                    code="emit_empty",
                    message_en="OpenSCAD emitter produced empty output.",
                    message_ja="OpenSCAD出力が空です。",
                )
            )
    except Exception as exc:  # noqa: BLE001
        issues.append(
            VerifyIssue(
                code="emit_failed",
                message_en=f"OpenSCAD emit failed: {exc}",
                message_ja=f"OpenSCAD生成失敗: {exc}",
            )
        )

    try:
        cadquery = emit_cadquery(working)
        dxf = emit_dxf(working)
        if "def build()" not in cadquery or len(dxf) < 80:
            raise ValueError("manufacturing emitter returned incomplete output")
    except Exception as exc:  # noqa: BLE001
        issues.append(
            VerifyIssue(
                code="manufacturing_emit_failed",
                message_en=f"STEP/DXF source generation failed: {exc}",
                message_ja=f"STEP/DXFソース生成失敗: {exc}",
            )
        )

    if vision_degraded and family == "shaft" and not _ir_has_revolve(working):
        issues.append(
            VerifyIssue(
                code="degraded_shaft",
                message_en="Vision degraded on a shaft drawing — revolve profile required.",
                message_ja="軸部品の図面でビジョンが劣化しました。回転プロファイルが必要です。",
                severity=hard,
            )
        )

    if vision_degraded and _is_single_flat_plate(working):
        issues.append(
            VerifyIssue(
                code="degraded_flat_plate",
                message_en="Vision degraded and the model is only a flat rectangle. Review the drawing views and trace the real part before generating.",
                message_ja="ビジョンが劣化し、モデルが単なる平板になっています。図面ビューを確認し、実形状をトレースしてから生成してください。",
                severity=hard,
            )
        )

    # A lone disk from the OCR-only fallback (vision produced no usable geometry)
    # is almost never the real part on a dimensioned mechanical drawing — a single
    # ø callout is usually a hole, not the outline. Fail closed to operator review.
    if vision_degraded and _is_single_disk(working):
        issues.append(
            VerifyIssue(
                code="degraded_disk",
                message_en="Vision degraded and the model is only a single disk (likely a hole diameter, not the part outline). Review the drawing and trace the real part before generating.",
                message_ja="ビジョンが劣化し、モデルが単一の円板になっています（穴径を部品外形と誤認した可能性）。図面を確認し、実形状をトレースしてから生成してください。",
                severity=hard,
            )
        )

    ocr_blob = ocr_text or ""
    # A part NAME is not a geometry statement. `_SHEET_METAL_KEYWORDS` matches
    # `bracket`, and RK01-00-002 is a 3 mm flat plate whose title block reads
    # "取付金具 (Mounting Bracket)" -- so the operator of a correctly modelled flat
    # plate was told a bend/unfold kernel was required (MEASURED 2026-09-11).
    # `bend_evidence` is the function whose whole job is this question, and it
    # already gates the bend REPAIR: two different answers to 'is this part bent'
    # is the defect. Ask it once.
    from factory_kernel.cad_j_repair import bend_evidence
    
    if bend_evidence(ocr_blob) is not None and (
        _ir_is_flat_rect_solid(working) or _is_flat_polygon_blank(working)
    ):
        if not (_ir_has_sheet_bend(working) or (
            _ir_has_formed_profile(working) and not _is_flat_polygon_blank(working)
        )):
            issues.append(
                VerifyIssue(
                    code="bend_geometry",
                    message_en=(
                        "Drawing indicates sheet-metal bends or formed geometry, but the model is a "
                        "flat plate. Bend/unfold kernel is required — confirm dimensions or trace the profile."
                    ),
                    message_ja=(
                        "図面は曲げ/板金/成形部品を示していますが、モデルは平板です。"
                        "曲げ展開カーネルが必要です — 寸法を確認するかプロファイルをトレースしてください。"
                    ),
                    severity=hard,
                )
            )

    if _count_labeled_parts(ocr_blob) >= 2 and len(working.entities) <= 1:
        issues.append(
            VerifyIssue(
                code="multi_part_drawing",
                message_en=(
                    "Drawing lists multiple parts on one sheet but only one solid was modeled. "
                    "Select which part to generate or split the sheet."
                ),
                message_ja=(
                    "1枚の図面に複数部品がありますが、モデルは1つだけです。"
                    "生成する部品を選ぶか、図面を分割してください。"
                ),
                severity=hard,
            )
        )

    from factory_kernel.resolve import materialize_dimensions

    off_plate = holes_off_plate_count(materialize_dimensions(working.model_dump()))
    if off_plate > 0:
        issues.append(
            VerifyIssue(
                code="holes_off_plate",
                message_en=(
                    f"{off_plate} hole(s) lie outside the plate outline after normalization. "
                    "Edit hole centers before generating."
                ),
                message_ja=(
                    f"{off_plate}個の穴が平板外にあります。"
                    "生成前に穴位置を編集してください。"
                ),
            )
        )

    # A PROFILE A REPAIR CHANGED IS NOT THE PROFILE THE DRAWING SHOWS, and the repair's
    # own note is not enough to say so. `_repair_self_crossing_outline` rebuilds a
    # self-crossing loop into the rectangle the sheet's overall states and raises
    # `outline_rebuilt` beside it; `_repair_impossible_arc_to_chord` replaces an arc that
    # describes no circle with its chord. Both leave a durable record on the metadata,
    # and both leave the corner radii and any notch OUT of the solid.
    #
    # MEASURED 2026-09-12 on the a flange, whose sheet says R5 on all four corners:
    # the metadata carried `outline_rebuilt_from_extent` and four `arc_chord_repair`
    # entries, the clarify list reached the job EMPTY, and with the holes finally right
    # nothing else was left to block it -- so a square-cornered plate shipped
    # `quote_ready`, score 1.0, saying nothing about the radii it had dropped. Where the
    # message went is not yet known; that it can go is the reason this asks the record
    # instead. The same lesson as `hole_position`: provenance the model carries is the
    # authority, a note travelling beside it is not.
    # A LOOP THAT CROSSES ITSELF IS NOT A BOUNDARY, and that is a fact about the shape,
    # so it is reported on its own rather than inferred from whichever other check
    # happened to fire. `_repair_self_crossing_outline` used to be reached because such a
    # path also tripped `dimension_target_not_a_rect` -- an accident: the moment a path
    # outline could satisfy its own `outline.w` (2026-09-12) that trigger vanished and
    # the flange kept an eleven-segment loop visiting three vertices three times each.
    # The condition a repair fixes has to be the condition that summons it.
    from factory_kernel.paths import path_crosses_itself

    _crossing = [
        str(e.id) for e in working.entities
        if type(e).__name__ == "PathEntity" and path_crosses_itself(e)
    ]
    if _crossing:
        issues.append(
            VerifyIssue(
                code="outline_self_crossing",
                message_en=(
                    f"The outline ({', '.join(_crossing)}) crosses itself, so what it "
                    "encloses depends on a fill rule rather than on the drawing. The "
                    "profile has to be rebuilt or redrawn before this is a part."
                ),
                message_ja=(
                    f"輪郭（{', '.join(_crossing)}）が自己交差しています。"
                    "囲む領域が図面ではなく塗り規則で決まってしまうため、"
                    "生成前に輪郭を作り直すか描き直す必要があります。"
                ),
                severity=hard,
            )
        )

    _repair_meta = working.metadata if isinstance(working.metadata, dict) else {}
    if _repair_meta.get("outline_rebuilt_from_extent") or _repair_meta.get("arc_chord_repair"):
        # ...UNLESS THE REBUILD KEPT WHAT THE SHEET STATES. A profile rebuilt from the
        # overall alone is missing whatever else the outline had; one rebuilt from the
        # overall AND the stated corner radius reproduces the blank the drawing
        # dimensions, and the radii -- the thing this gate exists to report -- are in the
        # solid. It stays visible as a warning, because the trace did fail and an unread
        # notch would still be absent, but it no longer blocks a quote on a part whose
        # every stated outline feature is modelled.
        _kept_corners = bool(_repair_meta.get("outline_rebuilt_corner_radius"))
        issues.append(
            VerifyIssue(
                code="outline_rebuilt",
                message_en=(
                    "The outline could not be traced as drawn and was rebuilt from the "
                    "dimensions the sheet states. Corner radii, notches and any arc that "
                    "could not be read are NOT in this profile — check the shape against "
                    "the drawing before quoting."
                ),
                message_ja=(
                    "輪郭を図面どおりに読み取れず、記載寸法から作り直しました。"
                    "角R・切欠き・読み取れなかった円弧は反映されていません。"
                    "見積前に形状を図面と照合してください。"
                ),
                severity="warn" if _kept_corners else hard,
            )
        )

    cutouts = [f for f in working.features if getattr(f, "kind", None) == "rect_cutout"]
    # A window the plan showed is cut through the WEB of a formed part (`ir.SideCut` kind
    # `rect`): still the window the sheet called out, not one that was never modelled.
    cutouts += [c for c in getattr(working, "side_cuts", None) or [] if getattr(c, "kind", None) == "rect"]
    slot_features = [
        f for f in working.features
        if getattr(f, "kind", None) == "feature"
        and (getattr(f, "feature_type", "") or "").strip().lower() in ("slot", "obround")
    ]
    if _SLOT_KEYWORDS.search(ocr_blob) and not cutouts and not slot_features:
        # A SLOT THE MODEL HOLDS AS A ROUND HOLE IS NOT A SLOT THAT WAS NEVER MODELLED.
        # `3-Φ12長穴` states three slots by their width and no length; the kernel cuts
        # them as three Ø12 holes, and this gate then said "none were modeled" -- a hard
        # block -- on a job whose six holes matched the sheet's six callouts (MEASURED
        # 2026-09-11, a customer sheet). When every counted feature has a stand-in, what is
        # missing is the slot LENGTH, and that is a note to confirm, not a refusal.
        from factory_kernel.hole_pattern import stated_slot_count

        holes = [f for f in working.features if getattr(f, "kind", None) == "hole"]
        holes += [c for c in getattr(working, "side_cuts", None) or [] if getattr(c, "kind", None) == "hole"]
        stated = stated_slot_count(ocr_blob)
        expected = _expected_feature_count(ocr_blob)
        if stated and expected and len(holes) >= expected:
            note = slot_length_note(stated)
            issues.append(
                VerifyIssue(
                    code=note["code"],
                    message_en=note["message_en"],
                    message_ja=note["message_ja"],
                    severity="warn",
                )
            )
        else:
            issues.append(
                VerifyIssue(
                    code="complex_drawing",
                    message_en=(
                        "Drawing shows rectangular slots/cutouts but none were modeled. "
                        "Trace cutout positions before generating."
                    ),
                    message_ja=(
                        "図面に角穴/スロット/開口がありますが、モデルに反映されていません。"
                        "生成前に開口位置をトレースしてください。"
                    ),
                    severity=hard,
                )
            )

    # Honesty gate: engineering features the model DETECTED but the deterministic
    # CAD did not represent must never pass as quote-ready silently. Structural
    # features with missing/invalid parameters (counterbore/countersink/slot/
    # obround/pocket/keyway) HARD-block; cosmetic edge features (chamfer/fillet/
    # thread/…) surface as an advisory so the operator confirms them.
    semantic = [f for f in working.features if getattr(f, "kind", None) == "feature"]
    unrealized = [f for f in semantic if not _feature_realized(f)]
    if unrealized:
        types = sorted(
            {(getattr(f, "feature_type", "") or "unknown").strip().lower() for f in unrealized}
        )
        structural = [t for t in types if t in STRUCTURAL_FEATURE_TYPES]
        issues.append(
            VerifyIssue(
                code="unrealized_feature",
                message_en=(
                    "Detected engineering feature(s) not represented in the generated CAD: "
                    f"{', '.join(types)}. Review/confirm before manufacturing."
                ),
                message_ja=(
                    "生成CADに未反映のエンジニアリング特徴があります: "
                    f"{', '.join(types)}。製造前に確認してください。"
                ),
                severity=hard if structural else "warn",
            )
        )

    # §4.2 — and say WHICH datum is missing. "unrealized_feature: counterbore" sends
    # an operator back to the drawing to work out which of three numbers we mean; the
    # codes below name the one. Only for features that are unrealized, so a feature the
    # emitter DID build is never re-litigated, and only once per code per part.
    seen_datum_codes: set[str] = set()
    for feat in unrealized:
        ftype = (getattr(feat, "feature_type", "") or "").strip().lower()
        params = getattr(feat, "params", None) or {}
        for item in datum_clarify(ftype, str(getattr(feat, "id", "?")), params):
            if item.code in seen_datum_codes:
                continue
            seen_datum_codes.add(item.code)
            issues.append(
                VerifyIssue(
                    code=item.code,
                    message_en=item.message_en,
                    message_ja=item.message_ja,
                    # An advisory: the hard block already came from the
                    # unrealized_feature gate above when the feature is structural.
                    # Raising it twice would double-count the score.
                    severity="warn",
                )
            )

    reprojection_dict = None
    if reprojection is not None:
        reprojection_dict = reprojection.to_dict()
        if not reprojection.ok:
            failed = [s for s in reprojection.scores if not s.ok]
            detail = (
                ", ".join(f"{s.view} IoU {s.iou:.2f}" for s in failed)
                or reprojection.note
                or "no view could be compared"
            )
            issues.append(
                VerifyIssue(
                    code=reprojection_issue_code(),
                    message_en=(
                        "The generated solid does not match the drawing when projected "
                        f"back into its views ({detail}). The numbers agree; the shape "
                        "does not."
                    ),
                    message_ja=(
                        "生成された立体を図面のビューへ投影し直したところ、形状が一致しません"
                        f"（{detail}）。寸法は一致していますが、形状が異なります。"
                    ),
                    severity=reprojection_severity(hard),
                )
            )

    errors = [i for i in issues if i.severity == "error"]
    score = max(0.0, 1.0 - 0.25 * len(errors) - 0.1 * len(issues))

    return VerifyReport(
        ok=len(errors) == 0,
        part_family=family,
        issues=issues,
        score=score,
        reprojection=reprojection_dict,
    )
