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

_SHAFT_KEYWORDS = re.compile(
    r"hohlwelle|hollow\s*shaft|\bwelle\b|\bshaft\b|stepped\s*shaft|軸|空心",
    re.IGNORECASE,
)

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
#: 2026-09-11 on RK01-00-002, a 38 x 80 plate with FOUR holes: `4-R3` (its corner radii)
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
#: MEASURED 2026-09-12 on 074-DUY, a sheet carrying three different parts in three
#: thicknesses -- `Part 1: SS4.5 Laser Cut (4 pcs)`, `Part 2: SS2.3 Laser Cut (4 pcs)`,
#: `Part 3: SS2.3 Bent (2 pcs)`, said five times over between a table and the headings.
#: `_count_labeled_parts` answered 0, `multi_part_drawing` never fired, and one
#: 420 x 507 plate was modelled for the lot of them.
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


def _count_labeled_parts(ocr_text: str) -> int:
    text = ocr_text or ""
    marks = set(_LABELED_PART_LINE.findall(text))
    marks |= {"part:" + n for n in _LABELED_PART_WORD.findall(text)}
    for m in _LABELED_PART_MARKDOWN.finditer(text):
        for g in m.groups():
            if g:
                marks.add(g)
    # Also count distinct circled numerals anywhere (①…⑩) when >=2 appear -- EXCEPT the
    # ones numbering a notes list, which is what a 注意事項 block is made of.
    #
    # MEASURED 2026-09-12 on the 80 x 80 flange, whose title block carries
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
    # 162-260701-940-BIN-162-CAD-162, which draws two obround slots and calls them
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


def _ir_feature_count(ir: SketchIR) -> int:
    # Hole-pattern gate counts HOLE features only. Concentric outline circles
    # (disk OD/ID) must not inflate the count vs OCR/CV bolt-hole callouts.
    holes = sum(1 for f in ir.features if getattr(f, "kind", None) == "hole")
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
    known = {str(getattr(e, "id", "")) for e in ir.entities}
    known |= {str(getattr(f, "id", "")) for f in ir.features}
    known.discard("")
    loose = 0
    for d in ir.dimensions:
        target = str(getattr(d, "target", "") or "").strip()
        if not target:
            continue
        root = target.split(".", 1)[0]
        if root and root not in known:
            loose += 1
    return loose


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
        # Conflicting OCR thickness pairs (0.25 vs 0.5) are review noise once a
        # sheet gauge is bound onto extrude — don't hard-block Generate on them.
        if (
            "thickness" in target
            or target in ("t", "depth", "extrude", "height")
            or target.endswith(".t")
        ):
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
        dim_sev = (
            "warn"
            if (
                _ir_has_sheet_bend(working)
                or _ir_has_formed_profile(working)
                or disk_ocr_noise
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
    
    if bend_evidence(ocr_blob) is not None and _ir_is_flat_rect_solid(working):
        if not (_ir_has_sheet_bend(working) or _ir_has_formed_profile(working)):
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
    # MEASURED 2026-09-12 on the 80 x 80 flange, whose sheet says R5 on all four corners:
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
    from factory_kernel.paths import path_revisits_a_vertex

    _crossing = [
        str(e.id) for e in working.entities
        if type(e).__name__ == "PathEntity" and path_revisits_a_vertex(e)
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
        # 2026-09-11, 074-NAM). When every counted feature has a stand-in, what is
        # missing is the slot LENGTH, and that is a note to confirm, not a refusal.
        from factory_kernel.hole_pattern import stated_slot_count

        holes = [f for f in working.features if getattr(f, "kind", None) == "hole"]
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
