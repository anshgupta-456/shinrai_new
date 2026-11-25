"""CAD-J repair loop — mutate SketchIR from verify failures, then re-verify.

This is the deterministic "repair loop or human review" bridge: when verify
finds a fixable mismatch (dimension drift, missing plate dims, hole count),
apply a repair operator and re-run verify.  Unfixable failures still emit
needs_clarify.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import copy
import math
import re
from typing import Any

from factory_kernel.constraint_graph import build_constraint_graph
from factory_kernel.hole_normalize import normalize_holes_in_plate
from factory_kernel.hole_pattern import parse_hole_pattern
from factory_kernel.ir import SketchIR, parse_sketch_ir
from factory_kernel.ir_from_constraints import ir_from_constraints


_RE_WXH = re.compile(
    r"(?<![\d.])(\d+(?:\.\d+)?)\s*[xX×]\s*(\d+(?:\.\d+)?)\s*(?:mm|in|\"|″)?",
    re.IGNORECASE,
)


def _safe_float(v: Any) -> float | None:
    if v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _clone_ir(ir: SketchIR) -> dict[str, Any]:
    return copy.deepcopy(ir.model_dump())


def _apply_dimension_match(
    ir_dict: dict[str, Any],
    ocr_text: str,
    *,
    tol: float = 0.6,
) -> dict[str, Any] | None:
    """If OCR has two distinct linear dims and IR rect differs, force rect to OCR."""
    # Accept family hint from metadata if available, otherwise default plate.
    family_hint = "plate"
    meta = ir_dict.get("metadata") if isinstance(ir_dict.get("metadata"), dict) else {}
    if isinstance(meta.get("part_family"), str):
        family_hint = meta["part_family"]
    elif isinstance(meta.get("fugu"), dict) and isinstance(meta["fugu"].get("part_family"), str):
        family_hint = meta["fugu"]["part_family"]
    graph = build_constraint_graph(ocr_text, part_family=family_hint)
    candidates = graph.distinct_linear_candidates()
    if len(candidates) < 2:
        return None

    ent = None
    idx = -1
    for i, e in enumerate(ir_dict.get("entities") or []):
        if isinstance(e, dict) and e.get("kind") == "rect":
            ent = e
            idx = i
            break
    if not ent or idx < 0:
        return None

    w = _safe_float(ent.get("width"))
    h = _safe_float(ent.get("height"))
    target_w, target_h = candidates[0], candidates[1]
    if w is None or h is None:
        return None

    if abs(w - target_w) > tol or abs(h - target_h) > tol:
        ent = dict(ent)
        ent["width"] = target_w
        ent["height"] = target_h
        ir_dict["entities"][idx] = ent
        return ir_dict
    return None


def _repair_hole_count(
    ir_dict: dict[str, Any],
    ocr_text: str,
) -> dict[str, Any] | None:
    """If OCR calls out N holes and IR has fewer, try to redistribute existing holes."""
    graph = build_constraint_graph(ocr_text, part_family=ir_dict.get("part_family", "plate"))
    expected = graph.expected_hole_count
    if expected < 2:
        return None

    features = list(ir_dict.get("features") or [])
    holes = [f for f in features if isinstance(f, dict) and f.get("kind") == "hole"]
    if len(holes) >= expected:
        return None
    # A ROW OF GUESSES IS NOT WORTH A LOCATED HOLE. This replaces every existing hole
    # with an evenly-spaced midline row, which is right when there is nothing to lose and
    # wrong the moment any hole was actually placed: `midline_default` is the weakest
    # source in the vocabulary and a CV ring on an ink station or a read coordinate is
    # among the strongest, so the swap inverts the evidence order the whole pipeline is
    # built on. MEASURED 2026-09-12 on an 80 x 80 flange: five holes corroborated by ink
    # stations became twelve in a line down the middle of the plate.
    #
    # WHERE THE LINE IS. One hole is a position; two or more are a PATTERN. The repair's
    # own contract is to "redistribute existing holes", and redistributing a single hole
    # into a row is exactly that -- a lone hole at the plate's centre is the shape the
    # vision model returns when it must put one somewhere, and `test_a_model_supplied_
    # centre_is_proposed_not_read` records that such a hole reaches the IR labelled
    # `read`, indistinguishable from a real reading. Spreading it out loses nothing.
    #
    # Two or more located holes at distinct places already describe a spacing the sheet
    # produced, and a uniform midline row carries none: replacing them destroys evidence
    # to satisfy a count. Holes that were themselves laid out never count -- re-laying
    # out a lay-out loses nothing either.
    from factory_kernel.ir import LAID_OUT_POSITION_SOURCES

    located = {
        (round(_safe_float((h.get("center") or [0, 0])[0]) or 0.0, 3),
         round(_safe_float((h.get("center") or [0, 0])[1]) or 0.0, 3))
        for h in holes
        if str(h.get("position_source") or "read") not in LAID_OUT_POSITION_SOURCES
    }
    if len(located) >= 2:
        return None

    # Find plate dims for redistribution
    plate = None
    for e in ir_dict.get("entities") or []:
        if isinstance(e, dict) and e.get("kind") == "rect":
            plate = e
            break
    if not plate:
        return None

    w = _safe_float(plate.get("width")) or 0
    h = _safe_float(plate.get("height")) or 0
    if w <= 0 or h <= 0:
        return None

    if holes:
        dia = _safe_float(holes[0].get("diameter")) or 10
    else:
        # ZERO holes modelled is the case this repair exists for — a sheet that states
        # `2-6.6キリ` and a solid with nothing in it. The old guard read the diameter from
        # `holes[0]` and so returned here, which meant the operator was told "4 called
        # out, 0 modelled" by a repair that had already declined to model any.
        # The callout carries the size; if it does not, DECLINE. A hole of invented
        # DIAMETER is worse than the honest gap, because it looks machinable.
        dia = parse_hole_pattern(ocr_text).diameter or 0.0
        if dia <= 0:
            return None
    # Create a single row of N holes centered along plate midline, evenly spaced
    margin = max(dia, min(w, h) * 0.15)
    usable = w - 2 * margin
    if usable <= 0:
        return None

    count = expected
    new_holes: list[dict[str, Any]] = []
    if count == 1:
        xs = [w / 2]
    else:
        step = usable / (count - 1)
        xs = [margin + step * i for i in range(count)]
    y = h / 2
    for i, x in enumerate(xs):
        new_holes.append(
            {
                "kind": "hole",
                "id": f"h_repair_{i}",
                "diameter": dia,
                "center": [round(x, 3), round(y, 3)],
                # The count is a reading (the n-phi callout); this ROW is not. Stamped so
                # the placeholder is distinguishable from a located hole everywhere it
                # travels, not only in the clarify list beside it.
                "position_source": "midline_default",
            }
        )

    # Remove old holes, keep non-hole features
    kept = [f for f in features if not (isinstance(f, dict) and f.get("kind") == "hole")]
    kept.extend(new_holes)
    ir_dict["features"] = kept
    return ir_dict


def _repair_bend_to_l_profile(
    ir_dict: dict[str, Any],
    ocr_text: str,
) -> dict[str, Any] | None:
    """Replace a flat-plate IR with an L-profile + sheet_bend when OCR says formed."""
    ops = ir_dict.get("ops") or []
    # A REPAIR THAT REPLACES **THE** PART MAY NOT RUN ON A DOCUMENT OF SEVERAL. This
    # rebuilds the IR from the constraint graph and returns that -- one part, one
    # profile -- so on a joined multi-page document it does not repair the bent part,
    # it deletes the others.
    #
    # MEASURED 2026-09-14 on 452-260702-100-KS-452. Its three pages had just started
    # carrying their own text into the join, so `曲げ` was finally visible to the
    # finalize repair; this fired on the COMBINED three-part IR and returned a single
    # `l_profile`. The operator went from three flat plates to one formed L and two
    # parts that had vanished -- which is the complaint that started this work, in
    # reverse. The bend belongs to a page, and is repaired there (`_repair_child_page`).
    _adds = [
        o for o in ops
        if isinstance(o, dict)
        and str(o.get("kind") or "") in ("extrude", "revolve", "loft")
        and str(o.get("op") or "add").lower() == "add"
    ]
    if len(_adds) > 1:
        return None
    if any(isinstance(o, dict) and o.get("kind") == "sheet_bend" for o in ops):
        return None
    if any(isinstance(o, dict) and o.get("kind") == "revolve" for o in ops):
        return None
    entities = ir_dict.get("entities") or []
    if any(isinstance(e, dict) and e.get("kind") == "polygon" for e in entities):
        return None

    blob = ocr_text or ""
    blob_l = blob.lower()
    # Case-insensitive: PixelRAG emits "L型" / "L-Bracket" / "flange".
    is_l = bool(re.search(r"l\s*型|l-profile|angle\s*bracket|l-bracket", blob_l, re.I)) or ("Ｌ型" in blob)
    is_bend = is_l or bool(
        re.search(
            r"曲げ|ベンド|板金|ブラケット|flange|bracket|sheet\s*metal|\bbend",
            blob,
            re.I,
        )
    )
    if not is_bend:
        return None

    family = "l_profile" if is_l else "sheet_metal_bend"
    bend_meta = _infer_bend_meta_from_ocr(blob)
    # NO LEGS READ, NO L. `_infer_bend_meta_from_ocr` is where a leg is decided -- at
    # least 20 mm, never the part's length, never a term of a length chain -- and when it
    # finds none, the constraint graph below would take the two largest numbers in the
    # text with no floor at all. MEASURED 2026-09-24 on 143-260302-5738-NGN page 2: the
    # vision model read the angle as 30 x 94 with three holes; the only numbers left in
    # the text were the drill sizes `3mm` and `4.5mm`, and they became the legs of a
    # 4.5 x 3 section that deleted the three holes and verified better. The flat part
    # the model read stays, and `bend_geometry` keeps saying it should be formed.
    if not bend_meta:
        return None
    graph = build_constraint_graph(ocr_text, part_family=family, bend=bend_meta)
    bend_ir, _conf = ir_from_constraints(graph, ocr_text)
    if not bend_ir:
        return None
    if not any(isinstance(o, dict) and o.get("kind") == "sheet_bend" for o in (bend_ir.get("ops") or [])):
        return None

    # Preserve OCR / provenance metadata from the failed flat IR.
    out = copy.deepcopy(bend_ir)
    base_meta = ir_dict.get("metadata") if isinstance(ir_dict.get("metadata"), dict) else {}
    out_meta = dict(out.get("metadata") or {})
    for key in ("ocr_text", "ocr_text_full", "document_context_text", "doc_markdown",
                "designer_brief", "designer_hero_page"):
        if key in base_meta and key not in out_meta:
            out_meta[key] = base_meta[key]
    out_meta["cad_j_bend_repair"] = True
    out_meta["part_family"] = family
    # A SHEET THAT NAMES A MULTI-BEND FORM, BUILT AS ONE L. The repair only knows how to
    # form a single 90° L, so `t3.2 Z曲げ` came back as an L and verified clean (audit
    # 2026-09-24, C5). Declining would return the part to a flat rect and undo a measured
    # win (single-page Z/L pages come back formed), so the part is still built -- and the
    # record says which form the sheet named, for the standing note.
    _form = re.search(r"(Z\s*曲げ|Ｚ\s*曲げ|U\s*曲げ|コ\s*の?\s*字|ハット|\bZ[- ]?bend|\bU[- ]?bend|\bhat\b)",
                      blob or "", re.I)
    if _form:
        out_meta["bend_form_mismatch"] = _form.group(1)
        # THE PLATE THIS L REPLACED, kept so the part can still be formed as what the sheet
        # names. The text gives two legs; the bend look (`vision/bend_look.py`) can say which
        # edges are bent and which way, and `bend_build.form_flat_plate` builds the Z or the
        # channel from the plan -- but only from the plan, which this repair is about to discard.
        out_meta["flat_before_bend_repair"] = {
            k: copy.deepcopy(ir_dict.get(k) or [])
            for k in ("entities", "ops", "features", "dimensions")
        }
    assumed = list((bend_meta or {}).get("assumed") or [])
    if assumed:
        # A gauge nobody read is a fabricated dimension (hard `synthetic_dimension`, and
        # the acceptance rule below declares it). The radius, angle and legs are the
        # formed part's shape; most drawings never print a radius or an angle, so those
        # are a standing note rather than a block (C5).
        out_meta["bend_assumed"] = assumed
        if "thickness" in assumed:
            fab = list(out_meta.get("fabricated_dimensions") or [])
            if "thickness" not in fab:
                fab.append("thickness")
            out_meta["fabricated_dimensions"] = fab
    out["metadata"] = out_meta
    # A REPAIR THAT ANNOUNCES WHAT IT CHANGED IS ALLOWED TO RAISE EXACTLY THAT --
    # `repair_verifies_better`'s own rule -- and this one announced nothing, so
    # everything it raised counted against it.
    #
    # Building a bend from a constraint graph FABRICATES the dimensions the drawing did
    # not state, and it says so on the metadata (`fabricated_dimensions`), which is what
    # `verify` turns into `synthetic_dimension`. Declaring it here is not a new claim:
    # it is the same fact, said where the acceptance rule can hear it.
    #
    # MEASURED 2026-09-14 on 452-260702-100-KS-452 pages 2 and 3. The repair retired
    # `bend_geometry` -- exactly the fault it was called for -- scored the same 0.65
    # either way, introduced `synthetic_dimension`, declared `[]`, and was refused. Both
    # folded parts shipped flat because the repair would not say what it had done.
    declared: list[dict[str, Any]] = []
    if out_meta.get("fabricated_dimensions"):
        declared.append({
            "code": "synthetic_dimension",
            "message_en": (
                "The bend was built from the drawing's words, so some of its dimensions "
                "were derived rather than read. Check the formed sizes before quoting."
            ),
            "message_ja": (
                "曲げ形状は図面の記述から生成したため、一部の寸法は読み取りではなく"
                "推定値です。見積前に成形後の寸法をご確認ください。"
            ),
        })
    out["clarify"] = declared
    return out


#: Words naming a forming OPERATION or a formed vessel. Deliberately absent: the
#: part-name nouns `bracket`, `flange`, `rib`/リブ and `溶接` -- and `sheet metal`/`板金`,
#: which name a MATERIAL LANE that a flat blank belongs to as much as a bent one
#: (tests/test_flat_sheet_is_not_bent.py: adding it turned a flat 1394x654 blank into
#: a bracket with an invented 228.9 mm third dimension). A noun that names the
#: part or one of its features says nothing about whether it was bent -- a flat plate
#: called a mounting bracket is still flat -- and treating one as evidence told the
#: operator of a correct 38 x 80 x 3 plate that it needed a bend kernel
#: (RK01-00-002, 2026-09-11). A genuinely bent part says 曲げ, 展開 or shows ブラケット.
#: `曲け` is `曲げ` with its dakuten lost, which is how PaddleOCR read every bend note on KS-452
#: page 2 (MEASURED 2026-11-25: `t2.3 一曲け`, `t3.2 こ伸け`); it is not a word of its own.
_BEND_EVIDENCE = re.compile(
    r"曲げ|曲け|曲り|折り|折曲|折り曲|ベンド|展開|受け皿|ホッパー|"
    r"(?<![A-Za-z])bend(?:ing|s)?(?![A-Za-z])|"
    r"(?<![A-Za-z])brake(?![A-Za-z])|flat\s*pattern|"
    r"(?<![A-Za-z])unfold(?:ed|ing)?(?![A-Za-z])|formed\s*part|"
    r"(?<![A-Za-z])(?:tray|hopper)s?(?![A-Za-z])|"
    r"(?<![A-Za-z])L[- ]?(?:profile|bracket|angle|字)|L型|アングル材?|ブラケット|"
    r"Side\s*View[\s\S]{0,200}?Total\s+Height",
    re.IGNORECASE,
)


def bend_evidence(ocr_text: str) -> str | None:
    """What in the text says this part is bent, or ``None``.

    MEASURED 2026-09-07 through the product API. `_infer_bend_meta_from_ocr` never asked
    whether the part was bent: its fallback takes "the top two distinct linears >= 20",
    which every drawing has, and then reads ANY R-number as the bend radius. On
    easy_drawing_1 -- a flat 80 x 80 x 8 flange whose four corners are R5 -- that returned
    {leg_a 80, leg_b 40, thickness 8, radius 5, angle 90} and the L-profile repair replaced
    the plate with a bracket extruded 160 mm. normaldrawing_1, whose sheet prints R551 and
    R576, is exposed to the same rule.

    A radius is not a bend. Two numbers are not a bend. The words above are.

    A TABLE CELL IS NOT A SIDE VIEW. The `Side View … Total Height` rule reads an L's side
    view; a doc-lane summary table puts `Side view` in the note column of the thickness
    row and `Total height` on the next row. MEASURED 2026-09-24 on 7098-260302-1668-TN, a
    flat 6 mm plate: once verify read the whole text (audit A5), that table made the plate
    "bent" and raised `bend_geometry` against it. A `Side View` inside a `| … |` row is
    skipped; every other word here still counts wherever it is.
    """
    text = ocr_text or ""
    for m in _BEND_EVIDENCE.finditer(text):
        if m.group(0)[:4].lower() == "side":
            line_start = text.rfind("\n", 0, m.start()) + 1
            if text[line_start:m.start()].lstrip().startswith("|"):
                continue
        return m.group(0)
    return None


_ITEM_HEAD = re.compile(
    r"(?im)^(?:#{1,6}\s*)?(?:Item\s+)?\d{1,2}[.)、:：]\s+\S"
)


def _item_blocks(text: str) -> list[str]:
    """Each PixelRAG `### Item N:` (or `1. Name`) section is one part.

    MEASURED 2026-09-13 on Metalman FAX 452-260702: Item 1 is a 50.3 mm L-bend
    and Item 2 is a 125 mm Z-bend. Reading Overall Length from the first and
    Overall Height from the second built one 50.3 x 125 angle that is on
    neither sketch.
    """
    blob = text or ""
    matches = list(_ITEM_HEAD.finditer(blob))
    if len(matches) < 2:
        return [blob]
    return [
        blob[m.start() : (matches[i + 1].start() if i + 1 < len(matches) else len(blob))]
        for i, m in enumerate(matches)
    ]


def _infer_bend_meta_from_ocr(ocr_text: str) -> dict[str, Any] | None:
    """Best-effort bend legs/thickness from PixelRAG markdown or dim harvest.

    Returns ``None`` unless the text ACTUALLY indicates a bend -- see `bend_evidence`.
    When the text lists several items, only the first bent item is read: the next
    item is a different part, not the other leg.
    """
    text = ocr_text or ""
    if bend_evidence(text) is None:
        return None
    blocks = _item_blocks(text)
    if len(blocks) >= 2:
        bent = [b for b in blocks if bend_evidence(b)]
        text = bent[0] if bent else blocks[0]
    # Prefer explicit flange/web thickness over a stray t=2 from another item.
    # PixelRAG wraps labels as **Flange Thickness:** 10 mm
    thick = None
    for pat in (
        r"(?:Flange|Web)\s+Thickness[:\*\s]*(\d+(?:\.\d+)?)\s*mm",
        r"(?:板厚|厚さ)[:\*\s]*(\d+(?:\.\d+)?)\s*mm",
        r"(?<![A-Za-z])Thickness[:\*\s]*(\d+(?:\.\d+)?)\s*mm",
        r"t\s*=\s*(\d+(?:\.\d+)?)\s*mm",
    ):
        m = re.search(pat, text, re.I)
        if m:
            cand = float(m.group(1))
            # Prefer structural thicknesses (≥3mm) when present; keep scanning.
            if cand >= 3.0:
                thick = cand
                break
            if thick is None and cand >= 1.0:
                thick = cand
    if thick is None:
        # THE GAUGE IS WRITTEN `t3.2`, NOT `t = 3.2`. Every pattern above wants a
        # separator, and a Japanese sheet writes the gauge tight against the `t` --
        # which is exactly what `harvest_sheet_thickness` exists to read, and it also
        # knows `3.2t`, `板厚` and the material-prefixed forms. MEASURED 2026-09-14:
        # 452-260702-100-KS-452 says `t3.2 L曲げ` twice and both bends were built at the
        # 2.0 mm default, a 60 % material error on a formed part.
        from factory_kernel.merge import harvest_sheet_thickness

        thick = harvest_sheet_thickness(text)

    # L-bracket overall / side-view legs (markdown-tolerant: **Overall Length:** 227 mm)
    leg_a = leg_b = None
    m = re.search(r"Overall\s+Length[:\*\s]*(\d+(?:\.\d+)?)\s*mm", text, re.I)
    if m:
        leg_a = float(m.group(1))
    m = re.search(r"Overall\s+Height[:\*\s]*(\d+(?:\.\d+)?)\s*mm", text, re.I)
    if m:
        leg_b = float(m.group(1))
    # Side-view total height is often the better second leg for L-brackets.
    m = re.search(r"Side\s*View[\s\S]{0,200}?Total\s+Height[:\*\s]*(\d+(?:\.\d+)?)\s*mm", text, re.I)
    if m:
        leg_b = float(m.group(1))
    m = re.search(r"Total\s+Height[:\*\s]*(\d+(?:\.\d+)?)\s*mm", text, re.I)
    if m and (leg_b is None or float(m.group(1)) < leg_b):
        # Prefer the smaller structural height when Overall Height is a bounding box.
        if leg_b is None or (50 <= float(m.group(1)) <= 400):
            leg_b = float(m.group(1)) if leg_b is None else min(leg_b, float(m.group(1)))
    # `ℓ = 2582` IS THE PART'S LENGTH, NOT A LEG. An L or a Z is a cross-section
    # extruded along its length, and `ℓ=` is how a drawing writes that length -- so the
    # number it carries belongs on the extrude and must be kept OUT of the legs, which
    # are the section's two sides.
    #
    # MEASURED 2026-09-14 on 452-260702-100-KS-452 page 3: `t3.2 L曲げ`, legs 70 and
    # 66.5, `ℓ=2582`. The leg fallback takes the two largest linears, so 2582 became a
    # leg; nothing supplied a length, so the extrude fell to its visible default of
    # `max(min(leg)*0.35, 20t, 25)` = 40 -- and a 2582 mm bar was modelled as a 2582 x 70
    # section 40 mm long. The `bend` dict has read `length` all along; nothing ever
    # gave it one.
    length = None
    # A LENGTH STATED AS A SUM IS A LENGTH. A long bar is dimensioned by the chain that
    # runs along it, and the doc lane copies that chain out verbatim rather than adding
    # it up: `Total Length: 25 + 49 + 160 + 49 + 650 + ...`. MEASURED 2026-09-14 on
    # 452-260702-100-KS-452 page 2 -- seventeen terms summing to exactly 2582, which is
    # the `ℓ=2582` written on page 3 for the same bar. Nothing read it, so the bar was
    # extruded by a guess.
    # AND EVERY TERM OF THAT CHAIN IS A POSITION ALONG THE BAR, not a side of its
    # section, so the leg fallback may not take one either. On page 2 the largest term
    # is 650 -- a gap between hole groups -- and it became a leg of a 125 mm section.
    chain_terms: set[float] = set()
    m_chain = re.search(
        r"(?:Total|Overall)\s+Length[:\*\s]*((?:\d+(?:\.\d+)?\s*\+\s*)+\d+(?:\.\d+)?)",
        text, re.I,
    )
    if m_chain:
        terms = [float(v) for v in re.findall(r"\d+(?:\.\d+)?", m_chain.group(1))]
        if len(terms) >= 2:
            length = sum(terms)
            chain_terms = set(terms)
    if length is None:
        m_len = re.search(r"(?:ℓ|\bL|\bl)\s*=\s*(\d+(?:\.\d+)?)", text)
        if m_len:
            try:
                cand = float(m_len.group(1))
            except ValueError:
                cand = 0.0
            if cand > 0:
                length = cand
    if length is None:
        m_len = re.search(r"(?:全長|長さ)[:\*\s]*(\d+(?:\.\d+)?)", text)
        if m_len:
            length = float(m_len.group(1))

    assumed: list[str] = []
    if leg_a is None or leg_b is None:
        assumed.append("legs")
        # Fall back to top two distinct linears excluding tiny thicknesses -- and the
        # length, which is the one number here that is certainly not a leg.
        from factory_kernel.merge import parse_ocr_dimensions

        linears = sorted(
            {
                d.value for d in parse_ocr_dimensions(text)
                if d.kind == "linear" and d.value >= 20
                and not (length is not None and abs(d.value - length) < 1e-6)
                and not any(abs(d.value - c) < 1e-6 for c in chain_terms)
            },
            reverse=True,
        )
        if len(linears) >= 2:
            leg_a = leg_a or linears[0]
            leg_b = leg_b or linears[1]
    if not leg_a or not leg_b:
        return None
    # WHAT WAS READ AND WHAT WAS ASSUMED. The gauge defaulted to 2.0, the inner radius was
    # the first `R<digits>` anywhere in the text -- case-insensitive, so `for 12`,
    # `Diameter 13` and a corner R5 all qualified -- and the angle was always 90, none of
    # it recorded, so an L built on those numbers verified clean (audit 2026-09-24, C5).
    # The radius is now read only from a bend-radius callout or a standalone uppercase R,
    # and every value this function had to supply is listed under `assumed`.
    if thick is None:
        assumed.append("thickness")
    thickness = thick or 2.0
    radius = max(thickness * 0.45, 1.0)
    m = (re.search(r"(?:内\s*R|曲げ\s*R)\s*(\d+(?:\.\d+)?)", text)
         or re.search(r"(?<![A-Za-z])R\s*(\d+(?:\.\d+)?)", text))
    if m:
        radius = float(m.group(1))
    else:
        assumed.append("radius")
    assumed.append("angle")
    meta: dict[str, Any] = {
        "leg_a": leg_a,
        "leg_b": leg_b,
        "thickness": thickness,
        "radius": radius,
        "angle_deg": 90.0,
        "assumed": assumed,
    }
    if length and length > 0:
        meta["length"] = length
    return meta


def _repair_impossible_arc_to_chord(
    ir_dict: dict[str, Any], ocr_text: str
) -> dict[str, Any] | None:
    """Replace an arc that cannot exist with the straight line between its ends.

    An arc whose radius is under half its own chord describes no circle, and `path_points`
    refuses it rather than growing it to fit -- growing it would invent a fillet the drawing
    never called for. That refusal is right, and on its own it costs the whole part:
    MEASURED 2026-09-10, easy_drawing_1 reached dimension_assignment and then shipped NO-CAD,
    an 80 x 80 x 8 flange the operator never saw, over one segment claiming R5 across a 40 mm
    chord.

    ALWAYS EMIT, NEVER CLAIM. The chord is the one substitution that adds nothing: it is the
    shortest path between the endpoints the reader gave, so the corner comes out square
    instead of rounded and no material is invented anywhere. `path_geometry_invalid` stays on
    the job as a HARD blocker, so the part is built and reviewable but never quote-ready
    while a segment nobody could read is still in it.
    """
    from factory_kernel.paths import PathGeometryError, arc_centre

    out = copy.deepcopy(ir_dict)
    repaired: list[str] = []
    for ent in out.get("entities") or []:
        if not isinstance(ent, dict) or ent.get("kind") != "path":
            continue
        cursor = ent.get("start")
        for seg in ent.get("segments") or []:
            if not isinstance(seg, dict):
                continue
            to = seg.get("to")
            if seg.get("kind") != "arc":
                cursor = to
                continue
            try:
                arc_centre(
                    (float(cursor[0]), float(cursor[1])),
                    (float(to[0]), float(to[1])),
                    float(seg.get("radius") or 0.0),
                    sweep=str(seg.get("sweep") or "ccw"),
                    large=bool(seg.get("large")),
                )
            except (PathGeometryError, TypeError, ValueError, IndexError):
                # Becomes a line to the SAME endpoint: the loop still closes where it did.
                seg["kind"] = "line"
                seg.pop("radius", None)
                seg.pop("sweep", None)
                seg.pop("large", None)
                repaired.append(str(ent.get("id") or "?"))
            cursor = to
    if not repaired:
        return None
    meta = out.setdefault("metadata", {})
    if isinstance(meta, dict):
        meta["arc_chord_repair"] = repaired
    return out


def _polygon_area(points: list[tuple[float, float]]) -> float:
    """The shoelace area of a closed polyline, unsigned."""
    if len(points) < 3:
        return 0.0
    total = 0.0
    for i, (x, y) in enumerate(points):
        nx, ny = points[(i + 1) % len(points)]
        total += x * ny - nx * y
    return abs(total) / 2.0


def _is_convex(points: list[tuple[float, float]]) -> bool:
    """Whether a closed polyline turns the same way at every vertex.

    The tolerance scales with the shape, because a flattened arc is a run of very short
    edges whose cross products are correspondingly tiny; an absolute epsilon would call
    a small part's smooth arc concave.
    """
    n = len(points)
    if n < 3:
        return False
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    span = max(max(xs) - min(xs), max(ys) - min(ys))
    if span <= 0:
        return False
    eps = (span ** 2) * 1e-6
    sign = 0
    for i in range(n):
        ax, ay = points[i]
        bx, by = points[(i + 1) % n]
        cx, cy = points[(i + 2) % n]
        cross = (bx - ax) * (cy - by) - (by - ay) * (cx - bx)
        if abs(cross) <= eps:
            continue                       # collinear: says nothing either way
        turn = 1 if cross > 0 else -1
        if sign and turn != sign:
            return False
        sign = turn
    return sign != 0


def _repair_outline_exceeding_stated_extent(
    ir_dict: dict[str, Any], ocr_text: str
) -> dict[str, Any] | None:
    """Re-seat an outline whose arcs bulge past the extent its own dimensions state.

    A radius is drawn INSIDE the part. Putting one on the end of a strip shortens the
    straight sides to make room for it; appending the cap to a full-length rectangle
    instead makes the part longer than the number written beside it.

    MEASURED 2026-09-13 on 596-260702-3147-BIN, a brass strip. The read was otherwise
    excellent -- 9 x 30, R4.5, three holes at 4.5 / 15 / 25.5 and the 4.5+10.5+10.5+4.5
    chain that sums to exactly 30 -- but the outline ran its sides the full 30 and then
    put the semicircular cap on top, so the part measured 34.5 against its own
    `outline.h` of 30. That is 15 % too much material on every piece, and it arrived as
    `dimension_target_not_a_rect` + `dimension_mismatch`, score 0.00, blocked.

    The stated number wins here not because a callout always outranks a shape, but
    because THIS shape contradicts itself: the path carries `outline.h = 30` and then
    spans 34.5. One of the two is wrong, and the one the drawing writes down is the one
    a person checked.

    Rebuilt through `rounded_rect_path`, whose arcs are tangent to the edges they join,
    so the result spans the stated extent exactly. Every arc keeps its own radius and
    returns to the corner it belongs to -- the cap that overshot the top comes back as
    the two top corners -- so nothing is invented and nothing rounded goes square.

    Declines rather than guesses when the outline is not a rectangle with rounded
    corners: a slanted edge, more than four arcs, an arc that sits at no corner, or a
    rebuild that would move a tenth of the area all mean this is some other shape, and
    `rounded_rect_path` is the wrong answer for it.
    """
    from factory_kernel.ir import parse_sketch_ir
    from factory_kernel.paths import path_extent, path_points, rounded_rect_path

    parsed = parse_sketch_ir(copy.deepcopy(ir_dict))
    if not parsed.ir:
        return None
    stated: dict[str, dict[str, float]] = {}
    for dim in parsed.ir.dimensions:
        target = str(getattr(dim, "target", "") or "").lower()
        if not target.endswith(".w") and not target.endswith(".h"):
            continue
        value = _safe_float(getattr(dim, "value", None))
        if value is None or value <= 0:
            continue
        stated.setdefault(target.rsplit(".", 1)[0], {})[target[-1]] = value

    out = copy.deepcopy(ir_dict)
    reseated: dict[str, Any] = {}
    for ent in parsed.ir.entities:
        eid = str(getattr(ent, "id", "") or "")
        if type(ent).__name__ != "PathEntity" or eid.lower() not in stated:
            continue
        want = stated[eid.lower()]
        w_mm, h_mm = want.get("w"), want.get("h")
        if not w_mm or not h_mm:
            continue                       # one number alone cannot place a corner
        try:
            x0, y0, x1, y1 = path_extent(ent)
            points = path_points(ent, on_impossible="chord")
        except Exception:
            continue
        drawn_w, drawn_h = x1 - x0, y1 - y0
        tol = max(0.05, 0.01 * max(w_mm, h_mm))
        over_w, over_h = (drawn_w - w_mm) > tol, (drawn_h - h_mm) > tol
        if not over_w and not over_h:
            continue                       # it fits: nothing to re-seat
        if (over_w and abs(drawn_h - h_mm) > tol) or (over_h and abs(drawn_w - w_mm) > tol):
            continue                       # both axes wrong: not an appended cap

        arc_count = sum(1 for s in ent.segments if type(s).__name__ == "ArcSegment")
        # A ROUNDED RECTANGLE IS CONVEX, and a notched one is not. Counting segments
        # looked like it separated them and does not: a bite out of one edge costs four
        # segments, which still leaves a plain outline inside eight. Such a shape passes
        # every other test here -- its lines are axis-aligned, its arcs are at corners --
        # and the rebuild fills the bite, quietly returning a part with no slot in it.
        # Convexity refuses that, and the L-profiles and re-entrant blanks with it,
        # while every shape `rounded_rect_path` can actually build stays convex.
        if arc_count > 4 or not _is_convex(points):
            continue
        corners = {
            "bottom_left": (x0, y0), "bottom_right": (x0 + w_mm, y0),
            "top_left": (x0, y0 + h_mm), "top_right": (x0 + w_mm, y0 + h_mm),
        }
        cursor = (float(ent.start[0]), float(ent.start[1]))
        radii: dict[str, float] = {}
        ok = True
        for seg in ent.segments:
            nxt = (float(seg.to[0]), float(seg.to[1]))
            if type(seg).__name__ == "ArcSegment":
                r = _safe_float(getattr(seg, "radius", None)) or 0.0
                if r <= 0:
                    ok = False
                    break
                for pt in (cursor, nxt):
                    name, dist = min(
                        ((n, math.dist(pt, c)) for n, c in corners.items()),
                        key=lambda pair: pair[1],
                    )
                    if dist > r * 1.5 + tol:
                        ok = False         # an arc that sits at no corner
                        break
                    radii[name] = max(radii.get(name, 0.0), r)
                if not ok:
                    break
            elif abs(nxt[0] - cursor[0]) > tol and abs(nxt[1] - cursor[1]) > tol:
                ok = False                 # a slanted edge: not a rounded rectangle
                break
            cursor = nxt
        if not ok or not radii:
            continue

        rebuilt = rounded_rect_path(w_mm, h_mm, radii, eid=eid)
        if len(rebuilt.get("segments") or []) <= 4:
            continue                       # every radius was capped away
        probe = parse_sketch_ir({
            "units": "mm", "view": "front", "entities": [rebuilt], "dimensions": [],
            "features": [],
            "ops": [{"kind": "extrude", "profile": eid, "height": 1.0}],
        })
        if not probe.ir or not probe.ir.entities:
            continue
        # RE-SEATING REMOVES THE OVERSHOOT; it never invents material. Comparing the
        # two areas for SIMILARITY would refuse the very case this exists for -- 596-BIN
        # loses 40 of 302 mm^2, all of it the cap that hung over the end -- so what is
        # checked is the direction.
        before = _polygon_area(points)
        after = _polygon_area(path_points(probe.ir.entities[0], on_impossible="chord"))
        if before <= 0 or after > before + tol * tol:
            continue

        for i, raw in enumerate(out.get("entities") or []):
            if isinstance(raw, dict) and str(raw.get("id") or "") == eid:
                out["entities"][i] = rebuilt
                break
        reseated[eid] = {
            "stated": [w_mm, h_mm],
            "was": [round(drawn_w, 3), round(drawn_h, 3)],
            "radii": {k: round(v, 3) for k, v in sorted(radii.items())},
        }
    if not reseated:
        return None
    meta = out.setdefault("metadata", {})
    if isinstance(meta, dict):
        meta["outline_reseated_in_extent"] = reseated
    return out


_PART_PAGE_PREFIX = re.compile(r"^p(\d+)[a-z]?_")
_PAGE_TEXT_LABEL = re.compile(r"^\[page (\d+)\][ \t]*$", re.M)


def _own_page_text(eid: str, text: str) -> str:
    """The text of the page a joined part came off, or the whole text.

    A joined document prefixes every part's ids with its page (`p1_outline`, `p2b_plate`)
    and labels each page's text `[page N]` (`page_catalog.PAGE_TEXT_MARK`). A part read
    alone has neither, and gets the text it was given.
    """
    m = _PART_PAGE_PREFIX.match(eid or "")
    labels = list(_PAGE_TEXT_LABEL.finditer(text or "")) if m else []
    chunks = [
        text[lab.end(): labels[i + 1].start() if i + 1 < len(labels) else len(text)]
        for i, lab in enumerate(labels) if m and lab.group(1) == m.group(1)
    ]
    return "\n".join(chunks) if chunks else (text or "")


def _repair_self_crossing_outline(
    ir_dict: dict[str, Any], ocr_text: str
) -> dict[str, Any] | None:
    """An outline that crosses itself becomes the rectangle its own dimensions state.

    MEASURED 2026-09-12 on an 80 x 80 x 8 SUS304 flange (4-M8 on P.C.D85, 4-M5, Ø12
    centre). The vision lane emitted an eleven-segment loop that visits (62, 40),
    (80, 40) and (62, 60.1) three times each -- a notch traced back and forth, not a
    boundary. The arcs in it could not exist either, so the job carried
    `path_geometry_invalid` and a score of 0.00, and the part the operator was shown
    was a shape the drawing does not contain.

    The substitution adds nothing the sheet did not say: the replacement is the
    W x H the IR's OWN dimensions carry for that outline (`outline.w`, `outline.h` --
    read off the drawing, ranked by evidence like any other dimension), and it is only
    made when the traced boundary is self-crossing, which a legitimate profile -- an L,
    a T, a bracket -- never is. `outline_rebuilt` stays on the job as a blocker: corner
    radii and any real notch are NOT in the rebuilt profile, so it is reviewable and
    never quote-ready until a human has looked at the shape.
    """
    from factory_kernel.ir import parse_sketch_ir
    from factory_kernel.merge import corner_radius_mm
    from factory_kernel.paths import path_crosses_itself

    parsed = parse_sketch_ir(ir_dict)
    if not parsed.ir:
        return None
    crossing = {
        str(e.id) for e in parsed.ir.entities
        if type(e).__name__ == "PathEntity" and path_crosses_itself(e)
    }
    if not crossing:
        return None

    # THE AXIS IS SOMETIMES IN THE DIMENSION'S NAME, NOT ITS TARGET. The vision model
    # writes the overall size as `{"id": "w", "target": "outline"}` as often as
    # `"target": "outline.w"`, and a joined document prefixes both (`p1_w` ->
    # `p1_outline`). MEASURED 2026-09-24 on 182-260302-NAM page 1 -- the flange this
    # operator was written for -- the only overall it carried was `p1_w = 80` /
    # `p1_h = 80` on the bare `p1_outline`, so the rebuild found no W x H and declined,
    # and the job shipped 0.0 with no solid. A dotted target still wins where both exist.
    _NAMED_AXIS = {"w": "w", "width": "w", "h": "h", "height": "h"}
    stated: dict[str, dict[str, float]] = {}
    by_name: dict[str, dict[str, float]] = {}
    for dim in ir_dict.get("dimensions") or []:
        if not isinstance(dim, dict):
            continue
        target = str(dim.get("target") or "")
        eid, _, prop = target.partition(".")
        if eid not in crossing:
            continue
        if not prop:
            prop = _NAMED_AXIS.get(str(dim.get("id") or "").lower().rsplit("_", 1)[-1], "")
            into = by_name
        else:
            into = stated
        if prop not in ("w", "h"):
            continue
        try:
            value = float(dim.get("value"))
        except (TypeError, ValueError):
            continue
        if value > 0:
            into.setdefault(eid, {})[prop] = value
    for eid, axes in by_name.items():
        for prop, value in axes.items():
            stated.setdefault(eid, {}).setdefault(prop, value)

    out = copy.deepcopy(ir_dict)
    rebuilt: list[str] = []
    rounded: dict[str, float] = {}
    entities = []
    for ent in out.get("entities") or []:
        eid = str(ent.get("id") or "") if isinstance(ent, dict) else ""
        wh = stated.get(eid)
        if not (isinstance(ent, dict) and ent.get("kind") == "path" and eid in crossing and wh
                and "w" in wh and "h" in wh):
            entities.append(ent)
            continue
        w, h = wh["w"], wh["h"]
        # THE CORNERS THE SHEET STATES ARE PART OF WHAT IT STATES. Rebuilding from the
        # overall alone squares off a blank the drawing draws rounded -- measured on the
        # 80 x 80 flange, `R5 (all four corners)`, shipped with four sharp corners.
        # Read from the part's OWN page: in a joined document the first R in the text
        # may belong to another part (2026-09-24, 182-NAM: page 2's R3 rounded page 1).
        r = corner_radius_mm(_own_page_text(eid, ocr_text or ""), min(w, h))
        if r and 0 < r < min(w, h) / 2:
            from factory_kernel.paths import ROUNDED_RECT_CORNERS, rounded_rect_path

            entities.append(rounded_rect_path(
                w, h, {c: r for c in ROUNDED_RECT_CORNERS}, eid=eid))
            rounded[eid] = r
        else:
            entities.append({
                "kind": "rect", "id": eid, "corner": [0.0, 0.0],
                "width": w, "height": h,
            })
        rebuilt.append(eid)
    if not rebuilt:
        return None
    out["entities"] = entities
    meta = out.setdefault("metadata", {})
    if isinstance(meta, dict):
        meta["outline_rebuilt_from_extent"] = rebuilt
        if rounded:
            # What the rebuild ACCOUNTED for, so the verifier can tell a profile that
            # reproduces the stated outline from one that merely fills its bounding box.
            meta["outline_rebuilt_corner_radius"] = rounded
    out["clarify"] = [
        *(out.get("clarify") or []),
        {
            "code": "outline_rebuilt",
            "message_en": (
                "The traced outline crossed itself, so the profile was rebuilt from the "
                "overall dimensions the drawing states. Corner radii and any notch are "
                "NOT in this profile — check the shape before quoting."
            ),
            "message_ja": (
                "読み取った輪郭が自己交差していたため、図面記載の外形寸法から輪郭を作り直しました。"
                "角R・切欠きは反映されていません。見積前に形状を確認してください。"
            ),
        },
    ]
    return out


def _repair_perimeter_holes(
    ir_dict: dict[str, Any],
    ocr_text: str,
) -> dict[str, Any] | None:
    """Place a perimeter pattern the sheet DESCRIBES and DIMENSIONS, or nothing.

    MEASURED 2026-09-14 on 452-260702-100-KS-452 page 1. `detect_circles` returns
    raw_count 0 on that fax, so no CV lane can ever find these holes; the sheet states
    them instead -- twelve in a rectangular perimeter, three a side, corners unoccupied,
    with two chains that each add up to the 308 mm side and between them locate every
    one. See `perimeter_holes` for the arithmetic and for why the COUNT is the guard.

    Offered BEFORE `hole_count`, which answers the same `feature_count_underfit` by
    laying holes out in a row: chain-located positions are better evidence than a row,
    so they have to be asked first.

    Declares what it added. `repair_verifies_better` allows a repair to raise exactly
    what it announces, and holes nobody measured are the thing an operator most needs
    told -- even when every number placing them came off the drawing.
    """
    from factory_kernel.hole_pattern import _read_stated_hole
    from factory_kernel.perimeter_holes import perimeter_hole_features

    entities = [e for e in (ir_dict.get("entities") or []) if isinstance(e, dict)]
    rects = [e for e in entities if str(e.get("kind") or "").lower() == "rect"]
    if len(rects) != 1:
        return None                    # which plate the pattern belongs to is not clear
    plate = rects[0]
    try:
        width = float(plate.get("width") or 0.0)
        height = float(plate.get("height") or 0.0)
    except (TypeError, ValueError):
        return None

    existing = [f for f in (ir_dict.get("features") or [])
                if isinstance(f, dict) and str(f.get("kind") or "") == "hole"]
    # THE BORE IS STATED ONCE, FOR THE WHOLE JOB. MEASURED 2026-09-14 on KS-452: page 1
    # draws both plates and never gives a hole size ("Hole Diameter: Not specified"),
    # while `穴は13φ` / `**Hole:** 13 φ` is written on page 2. A part read from its own
    # page therefore has every number that PLACES its holes and none that SIZES them.
    #
    # Only the bore is taken from the document. The chains that locate the holes stay
    # strictly page-local: another page's dimensions balancing against this plate's side
    # would put holes where that page's part has them.
    meta = ir_dict.get("metadata") if isinstance(ir_dict.get("metadata"), dict) else {}
    bore = _read_stated_hole(ocr_text or "")
    if bore is None:
        bore = _read_stated_hole(str(meta.get("document_ocr_text") or ""))
    if bore is None:
        return None                    # a hole with no diameter is not a hole
    holes = perimeter_hole_features(width, height, ocr_text or "", diameter=bore[0])
    if not holes or len(holes) <= len(existing):
        return None

    out = copy.deepcopy(ir_dict)
    keep = [f for f in (out.get("features") or [])
            if not (isinstance(f, dict) and str(f.get("kind") or "") == "hole")]
    out["features"] = keep + holes
    clarify = list(out.get("clarify") or [])
    if not any(isinstance(c, dict) and c.get("code") == "holes_placed_from_description"
               for c in clarify):
        clarify.append({
            "code": "holes_placed_from_description",
            "message_en": (
                f"{len(holes)} holes were placed from the drawing's written description "
                "and its dimension chains, not from anything measured in the ink. "
                "Check the pattern against the sheet before cutting."
            ),
            "message_ja": (
                f"{len(holes)}個の穴は、図面の記述と寸法チェーンから配置しました。"
                "線画から実測したものではありません。"
                "加工前に図面と穴配置を照合してください。"
            ),
        })
    out["clarify"] = clarify
    meta = out.get("metadata")
    if isinstance(meta, dict):
        meta["holes_placed_from"] = "description_chain"
        # The COUNT, on the record: `standing_notes` re-derives the operator's warning
        # from this every time, because a clarify rebuild drops one-off entries and this
        # one has to survive every commit point.
        meta["holes_placed_from_description"] = len(holes)
    return out


_REPAIR_OPERATORS: list[tuple[str, Any]] = [
    ("arc_to_chord", _repair_impossible_arc_to_chord),
    # BEFORE the rebuild-from-extent, which answers the same two codes by throwing the
    # arcs away entirely. Re-seating keeps them, so it has to be asked first.
    ("outline_exceeds_extent", _repair_outline_exceeding_stated_extent),
    ("self_crossing_outline", _repair_self_crossing_outline),
    ("bend_l_profile", _repair_bend_to_l_profile),
    ("dimension_match", _apply_dimension_match),
    # BEFORE `hole_count`, which answers the same code by laying holes out in a ROW.
    # Chain-located positions are better evidence than a row, so they are asked first.
    ("perimeter_holes", _repair_perimeter_holes),
    ("hole_count", _repair_hole_count),
]


def repair_ir_from_verify(
    ir_dict: dict[str, Any],
    ocr_text: str,
    *,
    max_rounds: int = 3,
    tol_mm: float = 0.6,
    skip: frozenset[str] | set[str] = frozenset(),
) -> dict[str, Any]:
    """Run fixable repair operators until verify passes or no progress.

    ``skip`` names operators this caller may not run. `repair_unbuildable_geometry` opens
    its gate on an UNBUILDABLE code and must not, once inside, lay a midline row of holes
    (`hole_count`) or resize the plate to the sheet's two largest numbers
    (`dimension_match`) just because those codes happened to be present too (audit
    2026-09-24, E4). The operators that ran are recorded in ``metadata.cad_j_repair``.
    """
    current = copy.deepcopy(ir_dict)
    applied: list[str] = []
    parsed = parse_sketch_ir(current)
    if not parsed.ir:
        return current

    for _ in range(max_rounds):
        # Defer verify import to runtime to avoid circular import at module load.
        from factory_kernel.verify import verify_sketch_ir
        report = verify_sketch_ir(parsed.ir, ocr_text=ocr_text)
        if report.ok:
            break
        codes = {i.code for i in report.issues}

        repaired = False
        for name, operator in _REPAIR_OPERATORS:
            if name in skip:
                continue
            if name == "dimension_match" and ("dimension_mismatch" not in codes):
                continue
            if name == "hole_count" and ("feature_count_underfit" not in codes):
                continue
            if name == "perimeter_holes" and (
                    "feature_count_underfit" not in codes):
                continue
            if name == "arc_to_chord" and ("path_geometry_invalid" not in codes):
                continue
            if name == "self_crossing_outline" and not (codes & {
                "outline_self_crossing", "path_geometry_invalid",
                "dimension_target_not_a_rect", "dimension_mismatch",
                "topology_mismatch", "holes_off_plate",
            }):
                continue
            if name == "bend_l_profile" and ("bend_geometry" not in codes):
                continue
            if name == "outline_exceeds_extent" and not (codes & {
                "dimension_target_not_a_rect", "dimension_mismatch",
            }):
                continue
            out = operator(current, ocr_text, tol=tol_mm) if name == "dimension_match" else operator(current, ocr_text)
            if out is not None:
                current = out
                applied.append(name)
                # Normalize holes so centers stay inside plate; disable if it would reset dim repair.
                normalized, _ = normalize_holes_in_plate(current, ocr_text=ocr_text)
                if normalized.get("entities") and current.get("entities") and len(normalized["entities"]) == len(current["entities"]):
                    current = normalized
                parsed = parse_sketch_ir(current)
                if parsed.ir:
                    current = parsed.ir.model_dump()
                repaired = True
                break
        if not repaired:
            break

    # `.get`, not `[...]`: an IR that needed no repair reaches here exactly as it came
    # in, and a hand-built one need not carry a metadata key at all (KeyError, 2026-09-12).
    if isinstance(current.get("metadata"), dict):
        current["metadata"]["cad_j_repair"] = {
            "rounds": max_rounds, "status": "completed", "applied": applied,
        }
    return current


def repair_operators_available() -> list[dict[str, str]]:
    return [
        {"name": name, "description": fn.__doc__ or ""}
        for name, fn in _REPAIR_OPERATORS
    ]
