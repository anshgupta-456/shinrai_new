"""Notes an IR's own record makes un-erasable.

A job's clarify list is REBUILT at every commit point -- the reset in
`_refresh_verify_on_operator_ir` exists so a stale verify report cannot keep a corrected
plate at needs_clarify -- and that reset disposed of everything: the stale entries it was
written for, the informational ones nobody missed, and the two notes a reading attaches
about its own geometry. MEASURED 2026-09-13 on 590-260625-9253-MH: Pipeline A placed one
slot on the plate's centreline with its length unread, said so twice, and the job
shipped `quote_ready` with an empty worklist -- a 12 x 12 "slot" for a 24 x 12 one.

Keeping every non-verify note instead flipped six previously quote-ready drawings to
review over `page_autoselected`, `arc_relief_unplaced` and a VLM's `op_profile_missing`
for a profile that plainly exists. So neither the note nor its code decides. The IR's
RECORD does: a feature whose ``position_source`` says it was laid out is a feature the
operator has to move, and a slot the metadata says has an unread length is one whose
length has to be confirmed. Those facts survive any rebuild because they are read off
the geometry each time, not carried as text.
"""
from __future__ import annotations

import re
from typing import Any

from factory_kernel.ir import LAID_OUT_POSITION_SOURCES
from factory_kernel.verify import (
    bend_dropped_note,
    described_holes_note,
    measured_corner_radius_note,
    outline_reseated_note,
    slot_length_note,
)

#: A slot the SHEET did not locate. `_slots_from_callouts` places a slot two ways --
#: evenly along the axis (`midline_default`) or symmetric about the centre with only
#: the pitch stated (`pitch_centred`, "the SPACING is the drawing's, the centring is
#: ours") -- and attaches the placement note to both. The shared laid-out set was
#: written for holes and does not carry `pitch_centred`; for a slot it must, or the
#: emitter and this rebuild would disagree about the same feature.
PLACED_SLOT_SOURCES: frozenset[str] = LAID_OUT_POSITION_SOURCES | {"pitch_centred"}


def placed_slot_note(count: int, *, by_model: int = 0) -> dict[str, str]:
    """The one wording for "these slots were placed, not located".

    ``by_model`` of them were placed by the vision model rather than laid out on the
    centreline, which the operator should be told in those words.
    """
    if by_model:
        return {
            "code": "slot_position",
            "message_en": (
                f"{count} slot(s) or window(s) are not located by the drawing: {by_model} "
                "were placed where the vision model put them. Move them to the drawn "
                "locations before quoting."
            ),
            "message_ja": (
                f"長穴・窓{count}個の位置は図面で特定されていません（{by_model}個は"
                "画像モデルの推定位置）。図面上の位置に移動してください。"
            ),
        }
    return {
        "code": "slot_position",
        "message_en": (
            f"{count} slot(s) read from the callout and placed on the centreline — the "
            "drawing does not state their positions. Move them to the drawn locations "
            "before quoting."
        ),
        "message_ja": (
            f"注記から長穴{count}個を読み取り、中心線上に配置しました。"
            "図面上の位置に移動してください。"
        ),
    }


def _note(code: str, en: str, ja: str) -> dict[str, str]:
    return {"code": code, "message_en": en, "message_ja": ja}


def _has_operator_thickness(ir: dict[str, Any]) -> bool:
    """A thickness a human typed answers every "this gauge was not read" note."""
    for d in ir.get("dimensions") or []:
        if not isinstance(d, dict) or str(d.get("source") or "") != "operator":
            continue
        target = str(d.get("target") or "")
        if target in ("thickness", "t") or target.endswith(".t") or "thickness" in str(d.get("id") or ""):
            return True
    return False


def _built_thickness(ir: dict[str, Any]) -> float | None:
    """The gauge the model is BUILT at: the one height every flat add-extrude shares.

    A formed profile (polygon / path) extrudes by its length, not its gauge, so it is not
    asked; two flat bodies at different heights have no single answer, and neither does
    an IR with no flat body.
    """
    formed = {
        str(e.get("id") or "") for e in ir.get("entities") or []
        if isinstance(e, dict) and e.get("kind") in ("polygon", "path")
    }
    heights = set()
    for o in ir.get("ops") or []:
        if (isinstance(o, dict) and o.get("kind") == "extrude"
                and str(o.get("op") or "add").lower() == "add"
                and str(o.get("profile") or "") not in formed):
            try:
                heights.add(round(float(o.get("height") or 0), 4))
            except (TypeError, ValueError):
                return None
    heights.discard(0.0)
    return heights.pop() if len(heights) == 1 else None


_THREAD_SPEC = re.compile(r"^\s*M\s*(\d+(?:\.\d+)?)", re.IGNORECASE)

#: A tapped hole needs engagement. Below a third of its nominal diameter in material there
#: is no thread to speak of, so the number the model was built at cannot be the gauge.
_THREAD_MIN_T_OVER_D = 1.0 / 3.0


def _thread_nominals(ir: dict[str, Any]) -> list[float]:
    """Nominal diameters (mm) of the metric threads the IR names, from its features and notes."""
    found: list[float] = []
    for f in ir.get("features") or []:
        if not isinstance(f, dict) or str(f.get("feature_type") or "") != "thread":
            continue
        params = f.get("params") if isinstance(f.get("params"), dict) else {}
        m = _THREAD_SPEC.match(str(params.get("spec") or ""))
        if m:
            found.append(float(m.group(1)))
    manuf = ir.get("manufacturing") if isinstance(ir.get("manufacturing"), dict) else {}
    for spec in manuf.get("thread_specs") or []:
        m = _THREAD_SPEC.match(str(spec))
        if m:
            found.append(float(m.group(1)))
    return found


def _thickness_questions(ir: dict[str, Any]) -> list[dict[str, str]]:
    """Two questions about the gauge the model is built at, asked only when the IR's own record
    says the answer is doubtful.

    MEASURED 2026-10-21 on a customer sheet. The sheet says `SS16 t =2枚`; PaddleOCR drops
    the `枚`, so `t =2` reads as a 2 mm gauge (it is a quantity: two pieces). Beside it the
    vision model proposed 5 mm, the model was extruded at 5, and the IR carried BOTH numbers
    with nothing to tell the operator they disagree -- on a plate whose M12 threads need
    ten times that. Neither number is a decision this pipeline can make; both are things it
    must not hide.

    * ``thickness_conflict`` -- an OCR thickness callout and the height the model is built at
      are different numbers.
    * ``thread_exceeds_thickness`` -- a thread bigger than three times the gauge it is cut in.
    """
    out: list[dict[str, str]] = []
    built = _built_thickness(ir)
    if built is None or built <= 0:
        return out
    callouts = sorted({
        round(float(d.get("value")), 4)
        for d in ir.get("dimensions") or []
        if isinstance(d, dict)
        and str(d.get("source") or "") == "ocr_callout"
        and ("thickness" in str(d.get("id") or "") or str(d.get("target") or "").endswith(("thickness", ".t")))
        and isinstance(d.get("value"), (int, float)) and d.get("value") > 0
    })
    # A joined document builds each part at its own gauge (a 4.5 mm strip beside a 2.3 mm one), so a
    # callout is only in conflict when NO part is built at it.
    heights = {
        round(float(o.get("height")), 4)
        for o in ir.get("ops") or []
        if isinstance(o, dict) and o.get("kind") == "extrude" and isinstance(o.get("height"), (int, float))
    } | {built}
    off = [c for c in callouts if all(abs(c - h) > max(0.05, 0.02 * h) for h in heights)]
    if off:
        stated = " / ".join(f"{c:g}" for c in off)
        out.append(_note(
            "thickness_conflict",
            f"The sheet's thickness callout reads {stated} mm but the model is built at "
            f"{built:g} mm. Confirm the gauge before quoting. (A note such as 't = 2枚' is a "
            "quantity — two pieces — not a thickness.)",
            f"図面の板厚表記は {stated} mm ですが、モデルは {built:g} mm で作成されています。"
            "見積前に板厚をご確認ください。（「t=2枚」のような表記は枚数であり、板厚ではありません。）",
        ))
    threads = _thread_nominals(ir)
    if threads and built < max(threads) * _THREAD_MIN_T_OVER_D:
        big = max(threads)
        out.append(_note(
            "thread_exceeds_thickness",
            f"The drawing calls for an M{big:g} thread but the model's thickness is only "
            f"{built:g} mm, too thin to hold it. The thickness is probably wrong — confirm it "
            "before quoting.",
            f"図面には M{big:g} のねじ指定がありますが、モデルの板厚は {built:g} mm しかなく、"
            "ねじ山を切れません。板厚が誤っている可能性があります。見積前にご確認ください。",
        ))
    return out


def _pcd_was_inferred(meta: dict[str, Any]) -> bool:
    if meta.get("pcd_inferred"):
        return True
    if str(meta.get("ocr_bolt_pcd_source") or "") in ("0.8od", "concentric_ring"):
        return True
    evidence = meta.get("hole_pattern_evidence")
    return isinstance(evidence, list) and "inferred_pcd:0.8od" in evidence


def _extent_disagrees_with_scale(binding: Any) -> str:
    """``"width 400 vs 516"`` when a bound extent is >10 % off what its outline measures.

    `dimension_binding` writes that disagreement only as a note string, and nothing read
    it; the re-projection gate the comments leaned on is advisory while it calibrates
    (audit 2026-09-24, D7). Not when the scale itself came from unverified spans -- then
    the disagreement is weak evidence -- and not inside the binder's own 5 % band.
    """
    if not isinstance(binding, dict):
        return ""
    notes = [str(n) for n in (binding.get("notes") or [])]
    if "scale_from_unverified_spans" in notes:
        return ""
    found: list[str] = []
    for n in notes:
        if "_disagrees_with_scale:" not in n:
            if n == "side_view_height_disagrees":
                found.append("side view height")
            continue
        name, _, vals = n.partition("_disagrees_with_scale:")
        try:
            bound, _, predicted = vals.partition("_vs_")
            b, p = float(bound), float(predicted)
        except ValueError:
            continue
        if b > 0 and p > 0 and abs(b - p) > 0.10 * max(b, p):
            found.append(f"{name} {b:g} vs {p:g}")
    return ", ".join(found)


def _ink_holes_off_print(ir: dict[str, Any], meta: dict[str, Any]) -> int:
    """Ink-measured holes whose diameter is none of the sizes the sheet states.

    Read from the ink lane's own record (`metadata.ink_holes.features`): a hole feature
    carries no `diameter_source` field, so the parsed IR has already forgotten it.
    """
    ink = meta.get("ink_holes") if isinstance(meta.get("ink_holes"), dict) else {}
    measured = [
        f for f in (ink.get("measured") or [])
        if isinstance(f, dict) and f.get("diameter_source") == "cv"
    ]
    if not measured:
        return 0
    text = str(meta.get("ocr_text_full") or meta.get("ocr_text") or "")
    try:
        from factory_kernel.feature_cap import stated_hole_sizes

        stated = stated_hole_sizes(text)
    except Exception:  # noqa: BLE001 -- a check that cannot run reports nothing
        return 0
    if not stated:
        return 0
    off = 0
    for f in measured:
        try:
            d = float(f.get("diameter") or 0)
        except (TypeError, ValueError):
            continue
        if d > 0 and not any(abs(d - s) <= 0.15 * s for s in stated):
            off += 1
    return off


_FORMED_LOOKS = frozenset({"l_profile", "sheet_metal_bend", "bend", "tray", "hopper", "box_or_tray"})
_ROUND_LOOKS = frozenset({"disk", "shaft", "flange"})


def _family_disputed(ir: dict[str, Any], record: Any) -> tuple[str, str] | None:
    """``(text, looked)`` when the look disagrees AND the solid followed the text.

    The page-triage look is recorded beside the text's family and acted on by nobody --
    by design, until the corpus says otherwise -- but a disagreement was written only to
    metadata that nothing read (audit 2026-09-24, F3). Flagging is not acting: the solid
    is untouched, and only a disagreement the built model actually embodies is reported.
    """
    if not isinstance(record, dict):
        return None
    text, looked = str(record.get("text") or ""), str(record.get("looked") or "")
    if not text or not looked or text == looked:
        return None
    ops = [o for o in (ir.get("ops") or []) if isinstance(o, dict)]
    kinds = {str(o.get("kind") or "") for o in ops}
    ents = {str(e.get("kind") or "") for e in (ir.get("entities") or []) if isinstance(e, dict)}
    formed = "sheet_bend" in kinds or "sheet_tray" in kinds or "loft" in kinds
    # A joined document keeps a formed part as its cross-section extruded along the bar.
    if not formed and "polygon" in ents:
        formed = any(
            o.get("kind") == "extrude" and float(o.get("height") or 0) > 12.0 for o in ops
        )
    if looked in _FORMED_LOOKS and not formed:
        return text, looked
    if looked in _ROUND_LOOKS and "revolve" not in kinds and "circle" not in ents:
        return text, looked
    return None


def _int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _decisions_the_reader_made(ir: dict[str, Any], meta: dict[str, Any]) -> list[dict[str, str]]:
    """Notes about a value the PIPELINE chose rather than read, re-derived from its record.

    Each of these used to exist only as a clarify item, and the reset at the API commit
    point erased every one of them before readiness was computed -- so a job carrying
    laid-out hole positions, an inferred P.C.D., a capped hole runaway or a gauge nobody
    read shipped `quote_ready` with an empty worklist (audit 2026-09-24, finding A1; the
    a flange of 2026-09-12 is the laid-out-holes case). Deriving them from the
    record is what lets them survive every rebuild, and lets them go away when the
    record says the fact is no longer true.

    They are all "confirm this value" notes, so an operator who CONFIRMS the model
    (`metadata.operator_confirmed`, set by the Review form's Generate and by /validate)
    has answered them. `multi_part_autoselected` is deliberately not in this list: its
    remedy is choosing the part, which rewrites the record, and a confirmation does not
    make an unchosen part the chosen one.
    """
    out: list[dict[str, str]] = []

    holes = [f for f in (ir.get("features") or [])
             if isinstance(f, dict) and f.get("kind") == "hole"]
    laid_out = sum(1 for f in holes
                   if str(f.get("position_source") or "read") in LAID_OUT_POSITION_SOURCES)
    # The vision model's own placement (K1). Not a LAID-OUT source -- that set also
    # drives `cad_j_repair`, which must keep treating a proposed hole as a located one --
    # but just as much a guess for the operator: measured 2026-09-07, it places 1 hole of
    # 17 within 2 %, and on normaldrawing_1 it put one hole at the plate's exact centre.
    proposed = sum(1 for f in holes if str(f.get("position_source") or "") == "vlm_proposed")
    if laid_out or proposed:
        parts_en, parts_ja = [], []
        if laid_out:
            parts_en.append(f"{laid_out} laid out by the pipeline")
            parts_ja.append(f"{laid_out}個は仮配置")
        if proposed:
            parts_en.append(f"{proposed} placed by the vision model")
            parts_ja.append(f"{proposed}個は画像モデルの推定位置")
        out.append(_note(
            "hole_position",
            f"{laid_out + proposed} hole position(s) were not measured from the drawing "
            f"({', '.join(parts_en)}). Check every hole position before quoting.",
            f"{laid_out + proposed}個の穴位置は図面から測定したものではありません"
            f"（{'、'.join(parts_ja)}）。見積前にすべての穴位置を確認してください。",
        ))

    if _pcd_was_inferred(meta):
        out.append(_note(
            "pcd_inferred",
            "The bolt-circle diameter (P.C.D.) was not read from the drawing; it was "
            "inferred from the part's size. Confirm the P.C.D. before quoting.",
            "ボルト円直径（P.C.D）は図面から読み取れず、部品寸法から推定しました。"
            "見積前にP.C.Dを確認してください。",
        ))

    overrun = _int(meta.get("feature_cap_overrun"))
    cap = meta.get("feature_cap")
    if isinstance(cap, dict):
        overrun = max(overrun, _int(cap.get("dropped_overrun")) + _int(cap.get("dropped_features_overrun")))
    if overrun > 0:
        out.append(_note(
            "hole_count_overrun",
            f"The vision model listed more features than the drawing supports; {overrun} "
            "were dropped and the best-supported ones kept. Confirm the hole count and "
            "positions before quoting.",
            f"画像モデルが図面の根拠を超えるフィーチャを列挙したため、{overrun}個を除外し"
            "根拠の強いものを残しました。見積前に穴数と位置を確認してください。",
        ))

    capped = _int(meta.get("feature_cap_dropped"))
    if capped > 0:
        out.append(_note(
            "hole_dropped_by_cap",
            f"{capped} hole(s) the vision model proposed were dropped as lying outside "
            "the outline. Check the drawing for holes the model has lost before quoting.",
            f"画像モデルが提案した穴のうち{capped}個を、外形の外にあるため除外しました。"
            "見積前に図面と照合し、欠落した穴がないか確認してください。",
        ))

    operator_t = _has_operator_thickness(ir)
    gauge = meta.get("gauge_unread")
    if isinstance(gauge, dict) and gauge and not operator_t:
        # The value the model is BUILT at, not the one recorded when the gauge was
        # snapped: the commit re-applies the model's own `<profile>.t` to the extrude, so
        # a 20 snapped to 19 ships at 20 (ks225, 2026-09-24) and the note said 19.
        built = _built_thickness(ir)
        used = f"{built:g}" if built is not None else gauge.get("used")
        out.append(_note(
            "gauge_unread",
            f"Material thickness was not read from the drawing; {used} mm is a proposed "
            "value. Confirm the gauge before quoting — it sets the material cost and the "
            "bend allowance.",
            f"板厚は図面から読み取れていません（{used} mm は推定値です）。"
            "見積前に必ず板厚をご確認ください。",
        ))
    if not operator_t:
        out.extend(_thickness_questions(ir))
    bend = meta.get("bend_read_by_model")
    if isinstance(bend, dict) and isinstance(bend.get("flange"), (int, float)):
        n_left = _int(bend.get("dimensions_not_carried"))
        n_holes = _int(bend.get("holes_carried"))
        n_bend = _int(bend.get("features_in_bend_zone"))
        flanges = [f for f in (bend.get("flanges") or []) if isinstance(f, dict)]
        if not flanges:
            flanges = [{"height": bend["flange"], "angle_deg": bend.get("angle_deg") or 90.0}]
        _edge_ja = {"top": "上辺", "bottom": "下辺", "left": "左辺", "right": "右辺"}
        _side_ja = {"up": "手前", "down": "奥"}
        what_en = " and ".join(
            f"a {float(f.get('height') or 0):g} mm flange"
            + (f" along the {f['edge']} edge" if f.get("edge") else "")
            + (f" bent {f['side']}" if len(flanges) > 1 and f.get("side") else "")
            + (f" at {float(f.get('angle_deg')):g}°" if f.get("angle_deg") not in (None, 90, 90.0) else "")
            for f in flanges
        )
        what_ja = "・".join(
            (f"{_edge_ja.get(f.get('edge'), '')}" if f.get("edge") else "")
            + f"フランジ高さ {float(f.get('height') or 0):g} mm"
            + (f"（{_side_ja.get(f.get('side'), '')}曲げ）" if len(flanges) > 1 and f.get("side") else "")
            + (f"（{float(f.get('angle_deg')):g}°）" if f.get("angle_deg") not in (None, 90, 90.0) else "")
            for f in flanges
        )
        out.append(_note(
            "bend_read_by_model_note",
            f"This part is shown formed with {what_en}, read by the vision model from the drawing — "
            "not from a dimension the OCR found. Confirm the flange heights, the edges they run along, "
            "which way they bend and the bend angles before quoting."
            + (f" {n_holes} hole(s) from the plan view are cut through the web where the plan shows them."
               if n_holes else "")
            + (f" {n_bend} hole(s) or window(s) would fall in a bend and are not modelled — check the "
               "drawing for them." if n_bend else "")
            + (f" {n_left} other dimension(s) on the sheet (corner radii, offsets) are not carried onto "
               "the formed part — check the drawing for them."
               if n_left else ""),
            f"この部品は、{what_ja}の曲げ品として表示しています。"
            "値は OCR の寸法ではなく画像モデルが図面から読み取りました。見積前にフランジ高さ・"
            "曲げ辺・曲げ方向・角度をご確認ください。"
            + (f"平面図の穴{n_holes}個はウェブ上の同じ位置に加工しています。" if n_holes else "")
            + (f"曲げ部にかかる穴・窓{n_bend}件はモデル化していません。図面をご確認ください。" if n_bend else "")
            + (f"図面のその他の寸法（角R、オフセット）{n_left}件は曲げ品に反映されていません。"
               if n_left else ""),
        ))
    section = meta.get("section_read_by_model")
    if isinstance(section, dict) and section.get("legs") and section.get("length"):
        legs_txt = " × ".join(f"{float(v):g}" for v in section["legs"])
        n_feat = _int(section.get("features_not_carried"))
        n_holes = _int(section.get("holes_placed"))
        refused = section.get("holes_refused")
        by_pixels = section.get("holes_from") == "face_view_pixels"
        n_rows = _int(section.get("holes_rows"))
        how = "its printed length" if section.get("length_from") == "printed" else "the sum of its printed chain"
        how_ja = "記載の長さ" if section.get("length_from") == "printed" else "寸法チェーンの合計"
        out.append(_note(
            "section_read_by_model_note",
            f"This part is shown as a bent bar: the {legs_txt} mm cross-section drawn on the sheet, "
            f"{float(section.get('thickness') or 0):g} mm thick, run {float(section['length']):g} mm long "
            f"({how}). The section, its bends and the length were read by the vision model from the "
            "drawing, not from dimensions the OCR found — confirm them before quoting."
            + (" Its leg lengths were settled from the section's two dimensioned faces and the face view's "
               "height." if section.get("legs_from") == "two_sided" else "")
            + (" The model could not trace the section's outline, so it was built as the letter "
               f"{section.get('looks_like') or ''} the sheet draws, each leg taken from the numbers printed "
               "around the section — check that the section's shape and orientation match the drawing."
               if section.get("legs_from") == "letter_and_numbers" else "")
            + (" Two of its legs look like ONE leg read on both faces and could not be settled — the "
               "section is probably wrong; check every leg." if section.get("legs_doubtful") else "")
            + (f" {n_holes} hole(s) along the bar were placed from the face view the model read — confirm "
               "their size, the leg they are on and their positions." if n_holes and not by_pixels else "")
            + (f" {n_holes} hole(s) in {n_rows} row(s) along the bar were counted from the drawing's own pixels "
               "in its face view and placed by the chains printed along and across it — confirm their size and "
               "positions." if n_holes and by_pixels else "")
            + (f" Holes along the bar were read but not placed ({refused}) — check the drawing for them."
               if refused else "")
            + (f" {n_feat} feature(s) read on the flat outline are not carried onto the bar — check the "
               "drawing for holes along it." if n_feat else ""),
            f"この部品は、図面の断面 {legs_txt} mm（板厚 {float(section.get('thickness') or 0):g} mm）を"
            f"長さ {float(section['length']):g} mm（{how_ja}）押し出した曲げ材として表示しています。"
            "断面・曲げ・長さは OCR ではなく画像モデルが図面から読み取りました。見積前にご確認ください。"
            + ("脚の長さは断面の両面寸法と面図の高さから確定しました。" if section.get("legs_from") == "two_sided" else "")
            + (f"断面の輪郭はたどれなかったため、図面の {section.get('looks_like') or ''} 形として、各脚の長さを"
               "断面まわりの記載寸法から取りました。断面の形と向きが図面どおりかご確認ください。"
               if section.get("legs_from") == "letter_and_numbers" else "")
            + ("2本の脚が同じ脚の両面寸法と思われ、確定できませんでした。断面が誤っている可能性があります。全脚をご確認ください。"
               if section.get("legs_doubtful") else "")
            + (f"長手方向の穴 {n_holes} 個は画像モデルが読んだ面図から配置しました。径・面・位置をご確認ください。"
               if n_holes and not by_pixels else "")
            + (f"長手方向の穴 {n_holes} 個（{n_rows} 列）は面図の画素から数え、長手・幅方向の記載寸法で配置しました。"
               "径と位置をご確認ください。" if n_holes and by_pixels else "")
            + (f"長手方向の穴は読み取りましたが配置していません（{refused}）。図面をご確認ください。"
               if refused else "")
            + (f"平らな輪郭で読んだ形状 {n_feat} 件は反映していません。長手方向の穴を図面でご確認ください。"
               if n_feat else ""),
        ))
    chained = meta.get("plate_from_chains")
    if isinstance(chained, dict) and (chained.get("to") or chained.get("sizes")):
        # one plate's record, or the join's sum of them
        sizes = chained.get("sizes") or [chained.get("to")]
        n_holes = _int(chained.get("holes"))
        dias = chained.get("diameters") or ([chained["diameter"]] if chained.get("diameter") else [])
        size_txt = ", ".join(f"{float(s[0]):g} × {float(s[1]):g}" for s in sizes if s)
        dia_txt = "/".join(f"Ø{float(d):g}" for d in dias)
        from_sheet = chained.get("diameter_from") == "sheet"
        cut = _int(chained.get("cut_corner_plates")) or (1 if chained.get("outline") == "polygon" else 0)
        unplaced = _int(chained.get("unplaced"))
        square = _int(chained.get("rounded_corners_square"))
        n_slots = _int(chained.get("slots"))
        size = chained.get("slot_size") if isinstance(chained.get("slot_size"), list) else None
        slot_txt = f" {float(size[0]):g} × {float(size[1]):g}" if size and len(size) == 2 else ""
        out.append(_note(
            "plate_from_chains_note",
            f"{len(sizes)} plate(s) were sized from the dimension chains printed around them ({size_txt} mm)."
            + (f" {cut} of them has a cut corner or a notch: its outline's corners were placed on the ticks of "
               "those chains." if cut else "")
            + (f" {square} rounded corner(s) drawn on that outline are built square: confirm the radius."
               if square else "")
            + (f" {n_slots} slot(s){slot_txt} were placed where the chain printed along them puts their ends; they "
               "are cut with round ends — confirm the end shape." if n_slots else "")
            + (f" {n_holes} hole(s) were counted from the drawing's own pixels and placed where those chains put "
               f"them, {dia_txt}" + (" (the size the sheet states once for its parts)" if from_sheet else "")
               + "." if n_holes else "")
            + (f" {unplaced} more hole(s) are called out but drawn where no printed dimension places them; they are "
               "not modelled." if unplaced else "")
            + " The chains were read by the vision model — confirm the sizes"
            + (", the hole positions and the hole size" if n_holes else "") + " before quoting.",
            f"板 {len(sizes)} 枚の寸法は、周囲に記載された寸法チェーンから求めました（{size_txt} mm）。"
            + (f"そのうち {cut} 枚は角の切り欠き・面取りがあり、輪郭の角をチェーンの目盛り位置に配置しました。" if cut else "")
            + (f"その輪郭に描かれた R 付きの角 {square} か所は角のまま作成しています。R をご確認ください。"
               if square else "")
            + (f"長穴・切抜 {n_slots} か所{slot_txt.strip() and '（' + slot_txt.strip() + '）'}は、沿って記載された"
               "寸法チェーンが示す端の位置に配置しました。端は丸形で作成しています。端の形状をご確認ください。"
               if n_slots else "")
            + (f"穴 {n_holes} 個は図面の画素から数え、そのチェーンが示す位置に配置しました（{dia_txt}"
               + ("、図面に一度だけ記載された穴径" if from_sheet else "") + "）。" if n_holes else "")
            + (f"他に穴 {unplaced} 個が指示されていますが、寸法で位置が示されていないためモデル化していません。"
               if unplaced else "")
            + "寸法チェーンは画像モデルが読み取りました。見積前に寸法"
            + ("・穴位置・穴径" if n_holes else "") + "をご確認ください。",
        ))
    details = meta.get("bracket_details_from_ink")
    if isinstance(details, dict) and any(
        k in details for k in ("web_corners", "flange_corners", "flange_hole")
    ):
        parts_en, parts_ja = [], []
        wc, fc, fh = details.get("web_corners"), details.get("flange_corners"), details.get("flange_hole")
        if isinstance(wc, dict) and wc:
            r = ", ".join(sorted({f"R{v:g}" for v in wc.values() if isinstance(v, (int, float))}))
            parts_en.append(f"{len(wc)} rounded corner(s) on the web's free end ({r})")
            parts_ja.append(f"ウェブ先端の角R {len(wc)}箇所（{r}）")
        if isinstance(fc, dict) and fc:
            r = ", ".join(sorted({f"R{v:g}" for v in fc.values() if isinstance(v, (int, float))}))
            parts_en.append(f"{len(fc)} rounded corner(s) on the flange ({r})")
            parts_ja.append(f"フランジの角R {len(fc)}箇所（{r}）")
        if isinstance(fh, dict) and isinstance(fh.get("diameter"), (int, float)):
            parts_en.append(f"a Ø{fh['diameter']:g} hole in the flange")
            parts_ja.append(f"フランジの Ø{fh['diameter']:g} 穴")
        assumed = (details.get("flange_free_edge") or {}).get("from") == "assumed"
        out.append(_note(
            "bracket_details_note",
            "Read from the drawing's plan and flange views by matching the radii and diameters the sheet "
            "states against what is drawn: " + "; ".join(parts_en) + "."
            + (" Which flange edge is the free one could not be seen from the corners, so it was taken to be "
               "the edge nearest the plan view — confirm it." if assumed else "")
            + " Confirm them before quoting.",
            "図面の平面図・フランジ図で、記載された R・径と描かれた形状を照合して読み取りました: "
            + "、".join(parts_ja) + "。"
            + ("フランジのどちらの辺が自由端かは角の形から判別できなかったため、平面図に近い辺としています。ご確認ください。"
               if assumed else "")
            + "見積前にご確認ください。",
        ))
    rounded = meta.get("corner_radii_from_ink")
    if isinstance(rounded, dict) and isinstance(rounded.get("corners"), dict):
        # one part's own record; the join sums these into {count, radii}
        rounded = {"count": len(rounded["corners"]), "radii": sorted(set(rounded["corners"].values()))}
    if isinstance(rounded, dict) and _int(rounded.get("count")) > 0:
        radii = ", ".join(f"R{v:g}" for v in (rounded.get("radii") or []) if isinstance(v, (int, float)))
        n = _int(rounded.get("count"))
        out.append(_note(
            "corner_radii_from_ink_note",
            f"{n} corner(s) are drawn rounded on the sheet and were modelled with the radius the sheet "
            f"states ({radii}). Which corner takes which radius comes from the drawn outline — confirm "
            "the corners before quoting.",
            f"図面上で丸められている角 {n}箇所を、図面記載の半径（{radii}）でモデル化しました。"
            "どの角にどの半径かは描かれた輪郭から判別しています。見積前に角をご確認ください。",
        ))
    copied = meta.get("hole_diameters_copied")
    if isinstance(copied, dict) and _int(copied.get("count")) > 0:
        n = _int(copied.get("count"))
        dias = ", ".join(f"Ø{d:g}" for d in (copied.get("diameters") or []) if isinstance(d, (int, float)))
        out.append(_note(
            "hole_diameter_copied_note",
            f"{n} hole(s) were added to complete the hole pattern the sheet's dimensions describe, "
            f"and were given the size of a neighbouring hole ({dias}). The sheet may call for a "
            "different diameter at some of them — check each hole size before quoting.",
            f"図面の寸法が示す穴パターンを完成させるため、{n}個の穴を追加し、隣接する穴の径（{dias}）を"
            "割り当てました。一部の穴は別の径である可能性があります。見積前に各穴の径をご確認ください。",
        ))
    slots = meta.get("slots_from_ink")
    if isinstance(slots, dict) and _int(slots.get("count")) > 0:
        listed = slots.get("slots")
        first = listed[0] if isinstance(listed, list) and listed and isinstance(listed[0], dict) else {}
        w, ln = first.get("width"), first.get("length")
        size = (f"{w:g} × {ln:g} mm" if isinstance(w, (int, float)) and isinstance(ln, (int, float))
                else "slot-sized")
        n = _int(slots.get("count"))
        out.append(_note(
            "slots_from_ink_note",
            f"{n} hole(s) are drawn as slots on the sheet and were modelled as {size} slots. "
            "The slot length is measured from the drawn symbol, not read from a dimension — "
            "confirm the length before quoting.",
            f"図面上で長穴として描かれている穴 {n}個を {size} の長穴としてモデル化しました。"
            "長さは寸法ではなく図面のシンボルから測定した値です。見積前に長さをご確認ください。",
        ))
    streams = meta.get("ocr_doclane_conflict")
    if isinstance(streams, dict) and streams:
        parts_en, parts_ja = [], []
        th = streams.get("thickness")
        if isinstance(th, dict) and not operator_t:
            parts_en.append(f"thickness {th.get('ocr')} vs {th.get('doc_lane')} mm")
            parts_ja.append(f"板厚 {th.get('ocr')} / {th.get('doc_lane')} mm")
        ov = streams.get("overall")
        if isinstance(ov, dict):
            fmt = lambda v: " x ".join(f"{x:g}" for x in (v or []))  # noqa: E731
            parts_en.append(f"overall {fmt(ov.get('ocr'))} vs {fmt(ov.get('doc_lane'))} mm")
            parts_ja.append(f"外形 {fmt(ov.get('ocr'))} / {fmt(ov.get('doc_lane'))} mm")
        if parts_en:
            # The deterministic OCR and the document reader state different numbers (K3).
            out.append(_note(
                "ocr_doclane_conflict",
                f"The OCR and the document reader disagree ({'; '.join(parts_en)}; OCR "
                "first). Confirm against the drawing before quoting.",
                f"OCRと文書読取の値が一致しません（{'、'.join(parts_ja)}。OCRが先）。"
                "見積前に図面で確認してください。",
            ))
    two_gauges = meta.get("gauge_conflict")
    if isinstance(two_gauges, dict) and two_gauges and not operator_t:
        vals = ", ".join(f"{v:g}" for v in (two_gauges.get("values") or []))
        out.append(_note(
            "gauge_conflict",
            f"The drawing states more than one sheet thickness ({vals} mm); "
            f"{two_gauges.get('used')} mm was used. Confirm the gauge before quoting.",
            f"図面に複数の板厚（{vals} mm）が記載されています。{two_gauges.get('used')} mm を"
            "採用しました。見積前に板厚を確認してください。",
        ))
    conflict = meta.get("thickness_conflict")
    if isinstance(conflict, (list, tuple)) and len(conflict) == 2 and not operator_t:
        out.append(_note(
            "material_thickness_conflict",
            f"The text gives a thickness of {conflict[0]} mm but the side view is drawn "
            f"{conflict[1]} mm deep; the drawn depth was used. Confirm the thickness.",
            f"注記の板厚は{conflict[0]} mmですが、側面図の奥行きは{conflict[1]} mmです。"
            "図面の奥行きを採用しました。板厚を確認してください。",
        ))
    commit = meta.get("thickness_conflict_commit")
    if isinstance(commit, dict) and commit and not operator_t:
        out.append(_note(
            "thickness_conflict",
            f"The drawing reads a thickness of {commit.get('read')} mm and the vision model "
            f"gave {commit.get('proposed')} mm; {commit.get('used')} mm was used. Confirm "
            "the thickness before quoting.",
            f"図面の板厚は{commit.get('read')} mm、画像モデルは{commit.get('proposed')} mm "
            f"でした。{commit.get('used')} mm を採用しました。見積前に板厚を確認してください。",
        ))
    reread = meta.get("size_note_reread")
    if isinstance(reread, dict) and reread and not operator_t:
        t = reread.get("thickness_mm")
        out.append(_note(
            "thickness_from_size_note",
            f"No thickness could be read from the drawing's text; {t} mm comes from a "
            "re-read of the material size note. Confirm against the sheet before quoting.",
            f"図面の文字から板厚を読み取れなかったため、材料サイズの記載を再読みして "
            f"{t} mm としました。見積前に図面でご確認ください。",
        ))

    conflicts = meta.get("edge_conflicts")
    if isinstance(conflicts, dict) and conflicts:
        shown = "; ".join(
            f"{edge}: {'/'.join(f'{v:g}' for v in (c.get('values') or []))}"
            for edge, c in list(conflicts.items())[:3] if isinstance(c, dict)
        )
        out.append(_note(
            "dimension_source_conflict",
            f"Two readings of equal standing disagree ({shown}); the larger was used. "
            "Confirm the size against the drawing before quoting.",
            f"同等の根拠を持つ2つの読み取り値が一致しません（{shown}）。大きい方を採用しました。"
            "見積前に図面で寸法を確認してください。",
        ))

    scale_note = _extent_disagrees_with_scale(meta.get("extent_binding"))
    if scale_note:
        out.append(_note(
            "extent_scale_disagreement",
            f"The part's size bound from its dimension ({scale_note}) disagrees with what "
            "the drawn outline measures at the sheet's own scale. Confirm the overall size "
            "before quoting.",
            f"寸法から読み取った部品寸法（{scale_note}）が、図面の縮尺で測った外形と一致しません。"
            "見積前に外形寸法を確認してください。",
        ))

    chains = meta.get("dimension_chains")
    if isinstance(chains, list):
        bad = [r for r in chains
               if isinstance(r, dict) and r.get("status") in ("corrected", "contradicted")]
        if bad:
            spans = ", ".join(f"{r.get('status')} (chain {r.get('total')})" for r in bad[:2])
            out.append(_note(
                "chain_sum_mismatch",
                f"The drawing's dimension chain does not add up to the size it states: "
                f"{spans}. Confirm which number is the part's size.",
                "寸法列の合計が記載寸法と一致しません。どちらが部品寸法か確認してください。",
            ))

    relief = meta.get("arc_relief")
    if isinstance(relief, dict) and relief:
        out.append(_note(
            "arc_relief_applied",
            f"An R{relief.get('radius')} arc was cut out of the {relief.get('edge')} edge "
            "from the dimensions beside the part. Confirm the profile before quoting.",
            f"部品横の寸法から、{relief.get('edge')}辺にR{relief.get('radius')}の円弧を"
            "切り欠きました。見積前に外形を確認してください。",
        ))

    split = meta.get("multi_body_split")
    if isinstance(split, dict) and split.get("set_aside"):
        n = len(split.get("set_aside") or [])
        out.append(_note(
            "multi_body_split",
            f"This sheet draws separate parts; this model is the largest and {n} other "
            "body(ies) were set aside. Select another part to model it instead.",
            f"この図面には独立した部品が描かれています。このモデルは最大のもので、"
            f"{n}個を対象外としました。別の部品が必要な場合は選択してください。",
        ))

    # A round "boss" no taller than its sheet, built as a hole through it
    # (`promote_flush_bosses_to_holes`). Said while that hole is still in the model.
    hole_ids = {str(f.get("id") or "") for f in (ir.get("features") or [])
                if isinstance(f, dict) and f.get("kind") == "hole"}
    flush = [b for b in (meta.get("bosses_read_as_holes") or [])
             if isinstance(b, dict) and str(b.get("id") or "") in hole_ids]
    if flush:
        sizes = ", ".join(f"Ø{float(b.get('diameter') or 0):g}" for b in flush)
        out.append(_note(
            "boss_read_as_hole",
            f"The reader called {sizes} a boss, but it rises no higher than the "
            f"{float(flush[0].get('sheet') or 0):g} mm sheet it sits in, so it was built as "
            "a hole through the sheet. Confirm it is a hole before quoting.",
            f"読み取りでは{sizes}をボスとしていますが、板厚"
            f"{float(flush[0].get('sheet') or 0):g} mmを超えないため、貫通穴としてモデル化しました。"
            "見積前に穴であることを確認してください。",
        ))

    disputed = _family_disputed(ir, meta.get("family_disagreement"))
    if disputed:
        out.append(_note(
            "part_family_disputed",
            f"The text reads this part as {disputed[0]}, but the page looks like "
            f"{disputed[1]}, and the model was built as the text says. Confirm the part's "
            "shape before quoting.",
            f"文字情報では{disputed[0]}ですが、図面の見た目は{disputed[1]}です。"
            "モデルは文字情報に基づいています。見積前に部品形状を確認してください。",
        ))

    layout = meta.get("hole_pitch_layout")
    grew = layout.get("grew") if isinstance(layout, dict) else None
    if isinstance(grew, dict) and grew:
        # The plate outline was stretched to a stated length to fit a hole row (B4).
        sizes = ", ".join(f"{k} → {v:g} mm" for k, v in list(grew.items())[:3]
                          if isinstance(v, (int, float)))
        out.append(_note(
            "outline_grown_from_stated_length",
            f"The plate outline was lengthened to a length stated on the sheet ({sizes}) so "
            "its hole row fits. Confirm the overall size before quoting.",
            f"穴列が収まるよう、図面記載の長さに合わせて外形を延長しました（{sizes}）。"
            "見積前に外形寸法を確認してください。",
        ))

    ink_off = _ink_holes_off_print(ir, meta)
    if ink_off:
        # A hole MEASURED in the ink whose size is none the sheet states: the ink Ø was
        # kept with only a lane note (audit 2026-09-24, K5). Either the scale or the print
        # is wrong, and the operator is the one to say which.
        out.append(_note(
            "diameter_conflict",
            f"{ink_off} hole(s) measured in the drawing match none of the hole sizes it "
            "states. Confirm the hole sizes before quoting.",
            f"図面から実測した穴{ink_off}個の径が、図面記載のどの穴径とも一致しません。"
            "見積前に穴径を確認してください。",
        ))

    off_print = _int(meta.get("hole_diameter_unread"))
    if off_print > 0:
        # A hole whose size matches none of the sizes the sheet states (D4).
        out.append(_note(
            "hole_diameter_unread",
            f"{off_print} hole diameter(s) match none of the sizes the drawing states. "
            "Confirm the hole sizes before quoting.",
            f"{off_print}個の穴径が図面記載のどの寸法とも一致しません。見積前に穴径を確認してください。",
        ))

    label = meta.get("extent_label_conflict")
    if isinstance(label, dict) and label:
        lw, lh = (label.get("label") or [None, None])[:2]
        mw, mh = (label.get("model") or [None, None])[:2]
        out.append(_note(
            "extent_label_conflict",
            f"The overall size {lw:g} x {lh:g} mm comes only from the document reader's text, "
            f"and the drawing read as {mw:g} x {mh:g} mm. Confirm the part's overall size "
            "before quoting." if all(isinstance(v, (int, float)) for v in (lw, lh, mw, mh))
            else "The overall size comes only from the document reader's text and disagrees "
                 "with the drawing. Confirm it before quoting.",
            "外形寸法は文書読取のテキストのみに基づいており、図面の読み取り値と一致しません。"
            "見積前に外形寸法を確認してください。",
        ))

    unsized = _int(meta.get("hole_size_unread"))
    if unsized > 0:
        # A size supplied by the text-only designer brief, or its 7 mm default (C4).
        out.append(_note(
            "hole_size_unread",
            f"{unsized} hole diameter(s) were not read from the drawing and were filled "
            "from the design brief or a default. Confirm the hole sizes before quoting.",
            f"{unsized}個の穴径は図面から読み取れず、設計ブリーフまたは既定値で補いました。"
            "見積前に穴径を確認してください。",
        ))

    form = meta.get("bend_form_mismatch")
    if form:
        out.append(_note(
            "bend_form_mismatch",
            f"The drawing names a {form} form, but the model was built as a single 90° L "
            "bend. Correct the profile before quoting.",
            f"図面は「{form}」形状を示していますが、モデルは単一の90° L曲げで作成されています。"
            "見積前に形状を修正してください。",
        ))

    bend_assumed = [a for a in (meta.get("bend_assumed") or []) if a in ("radius", "legs")]
    if bend_assumed:
        # The formed profile's shape rests on values the sheet did not state (C5). The
        # 90° angle alone is not reported: an L is drawn square far more often than not.
        what = " and ".join({"radius": "inner bend radius", "legs": "leg lengths"}[a]
                            for a in bend_assumed)
        what_ja = "・".join({"radius": "内曲げ半径", "legs": "脚長さ"}[a] for a in bend_assumed)
        out.append(_note(
            "bend_assumed",
            f"The bent profile's {what} were not read from the drawing and were assumed. "
            "Confirm them before quoting — they set the flat length.",
            f"曲げ形状の{what_ja}は図面から読み取れず、仮定値を使用しています。"
            "展開長に影響するため、見積前に確認してください。",
        ))

    repaired_away = _int(meta.get("features_dropped_by_repair"))
    if repaired_away > 0:
        # A geometry repair that verified better with fewer features than it was given (E3).
        out.append(_note(
            "features_dropped_by_repair",
            f"A geometry repair was accepted that removed {repaired_away} hole(s)/"
            "feature(s) from the model. Check the model against the drawing and add any "
            "missing features before quoting.",
            f"形状修正により穴・フィーチャ{repaired_away}個がモデルから削除されました。"
            "図面と照合し、不足しているフィーチャを追加してから見積もってください。",
        ))

    lost = _int(meta.get("bend_repair_dropped_features"))
    if lost > 0:
        # The flat plate was rebuilt as a formed part and the rebuild does not carry
        # features into the formed frame (audit 2026-09-24, E2).
        out.append(_note(
            "bend_repair_dropped_features",
            f"The part was rebuilt as a bent (formed) profile from the drawing's bend "
            f"notes, and {lost} hole(s)/feature(s) of the flat model were not carried "
            "over. Add them back before quoting.",
            f"図面の曲げ指示から曲げ形状に再構築したため、平板モデルの穴・フィーチャ"
            f"{lost}個が引き継がれていません。見積前に追加してください。",
        ))

    pages = meta.get("pages_modelled")
    if meta.get("keep_all_bodies") and isinstance(pages, list) and len(pages) >= 2:
        out.append(_note(
            "pages_modelled",
            f"This model holds {len(pages)} separate parts placed side by side, one per "
            "page or drawn part. Confirm the set, or select one part to model it alone.",
            f"このモデルには{len(pages)}個の別部品が横に並んでいます。"
            "構成を確認するか、1部品を選択して単独で読み込んでください。",
        ))

    if meta.get("operator_confirmed"):
        return []
    return out


def standing_notes(ir: dict[str, Any] | None) -> list[dict[str, str]]:
    """Clarify entries the IR's own record requires, in a fixed order.

    * ``slot_position`` when any slot feature carries a laid-out ``position_source``;
    * ``slot_length_note`` when ``metadata.slot_length_unread`` is a positive count;
    * ``corner_radius_measured_note`` when ``metadata.corner_radii_from_ink`` holds
      radii the reader measured off the outline rather than read from a callout;
    * ``outline_reseated_note`` when ``metadata.outline_reseated_in_extent`` records an
      outline rebuilt to fit the size its own dimensions state;
    * ``bend_dropped_on_join`` when ``metadata.bends_dropped_on_join`` records a folded
      part that had to be shown flat because the emitter forms only one solid;
    * ``holes_placed_from_description`` when ``metadata.holes_placed_from_description``
      counts holes placed from the sheet's words and chains rather than from its ink;
    * the reader's own decisions -- laid-out hole positions, an inferred P.C.D., a capped
      hole runaway, an unread or conflicting gauge, a corrected dimension chain, an arc
      relief, a multi-body split, a multi-part join -- until the operator confirms the
      model (see ``_decisions_the_reader_made``);
    * ``multi_part_autoselected`` while the record says nobody chose the part.

    Empty for an IR whose record holds none of these.
    """
    if not isinstance(ir, dict):
        return []
    placed = 0
    by_model = 0
    for f in ir.get("features") or []:
        if not isinstance(f, dict):
            continue
        # A slot or window the vision model placed is placed too (audit 2026-09-24, B3):
        # it had no label, so it read as located, and its mere presence satisfied the
        # slot/cut-out gate that would otherwise have asked.
        where = str(f.get("position_source") or "read")
        if f.get("kind") == "rect_cutout":
            if where == "vlm_proposed":
                placed += 1
                by_model += 1
            continue
        if f.get("kind") != "feature":
            continue
        if str(f.get("feature_type") or "") not in ("slot", "obround"):
            continue
        if where in PLACED_SLOT_SOURCES:
            placed += 1
        elif where == "vlm_proposed":
            placed += 1
            by_model += 1
    out: list[dict[str, str]] = []
    if placed:
        out.append(placed_slot_note(placed, by_model=by_model))
    meta = ir.get("metadata") if isinstance(ir.get("metadata"), dict) else {}
    try:
        unread = int(meta.get("slot_length_unread") or 0)
    except (TypeError, ValueError):
        unread = 0
    if unread > 0:
        out.append(slot_length_note(unread))
    measured = meta.get("corner_radii_from_ink")
    if isinstance(measured, dict) and measured:
        try:
            radii = {str(k): float(v) for k, v in measured.items() if float(v) > 0}
        except (TypeError, ValueError):
            radii = {}
        if radii:
            out.append(measured_corner_radius_note(radii))
    reseated = meta.get("outline_reseated_in_extent")
    if isinstance(reseated, dict) and reseated:
        out.append(outline_reseated_note(reseated))
    dropped = meta.get("bends_dropped_on_join")
    if isinstance(dropped, list) and dropped:
        out.append(bend_dropped_note(dropped))
    # Holes whose POSITIONS are the drawing's own chains but whose existence nothing in
    # the ink corroborates. Re-derived here because a clarify rebuild drops one-off
    # entries, and this one must reach the operator every time.
    try:
        described = int(meta.get("holes_placed_from_description") or 0)
    except (TypeError, ValueError):
        described = 0
    if described > 0:
        out.append(described_holes_note(described))
    out.extend(_decisions_the_reader_made(ir, meta))
    # A model built from OCR alone -- no vision read, no Pipeline A geometry. The
    # `vision_degraded` flag chose which clarify list a job kept and nothing else: its
    # note was erased at the commit point and readiness never read the flag, so a
    # fallback plate with one feature and a clean verify was quoted (audit 2026-09-24,
    # A3). Keyed on `ocr_only_fallback`, not on `vision_degraded`, because the grounded
    # Pipeline A route sets that flag too and its read is the evidence-based one.
    # Nor on `vision_degraded` at all: the API's bolt repair pops that flag (finding E1).
    # Confirming the model does not answer it -- AGENTS.md: a confirmation never softens
    # degraded vision -- but validating every element does.
    if meta.get("ocr_only_fallback") and not meta.get("hitl_validated"):
        out.append(_note(
            "vision_degraded",
            "Automatic vision failed — geometry was inferred from OCR only. Review every "
            "dimension before quoting.",
            "ビジョン読取に失敗したため、OCRのみから形状を推定しました。"
            "見積前に全寸法を確認してください。",
        ))
    # WHAT THE 26B QA SAID. Its mismatches were clarify items the commit reset erased,
    # although its docstring promises it "can DOWNGRADE a ready extraction" (audit
    # 2026-09-24, A8). A QA that did not run is fail-soft by design unless the deployment
    # REQUIRES it. Answered by a confirming operator, like any "check this" note.
    qa = meta.get("qa_reverify")
    if isinstance(qa, dict) and not meta.get("operator_confirmed"):
        if qa.get("consistent") is False and _int(qa.get("count")) > 0:
            out.append(_note(
                "qa_mismatch",
                f"The drawing QA found {_int(qa.get('count'))} mismatch(es) between the "
                "model and the drawing. Review them before quoting.",
                f"図面QAがモデルと図面の不一致を{_int(qa.get('count'))}件検出しました。"
                "見積前に確認してください。",
            ))
        elif qa.get("required") and qa.get("unavailable"):
            out.append(_note(
                "qa_unavailable",
                "Drawing QA is required but did not run. Review the model before quoting.",
                "必須の図面QAが実行されませんでした。見積前にモデルを確認してください。",
            ))
    # A selected part that could not be located, so the whole sheet was read for it (G3).
    if meta.get("part_scope") == "whole_page" and not meta.get("operator_confirmed"):
        out.append(_note(
            "part_not_located",
            "The selected part could not be located on the sheet, so the whole sheet was "
            "read for it and other parts' callouts may be mixed in. Check the model "
            "against that part before quoting.",
            "選択した部品を図面上で特定できなかったため、図面全体を読み取りました。"
            "他の部品の寸法が混在している可能性があります。見積前に確認してください。",
        ))
    # Pages that are screenshots of a CAD program's dialogs were not modelled as parts; the
    # parameters on them usually describe features of the part that WAS (2026-09-25,
    # a customer sheet: the hole and slot patterns of page 1, typed into a dialog).
    screens = meta.get("pages_software_screens")
    if isinstance(screens, list) and screens:
        where = ", ".join(str(p) for p in screens)
        out.append(_note(
            "software_screen_pages",
            f"Page(s) {where} are screenshots of a CAD program's dialogs, not drawings of "
            "separate parts, and were not modelled. Their parameters may describe features "
            "of the drawn part — check the model against them before quoting.",
            f"{where}ページはCADソフトの画面のスクリーンショットで、別部品の図面ではないため"
            "モデル化していません。記載のパラメータが部品の形状を示している可能性があります。"
            "見積前にモデルと照合してください。",
        ))
    # A part of a joined document that did not make it into the model (G2). Not answered
    # by a confirmation: the part is missing, and confirming the model does not add it.
    missing = meta.get("parts_without_body")
    if isinstance(missing, list) and missing:
        where = ", ".join(
            f"page {m.get('page')}{m.get('suffix') or ''}" for m in missing if isinstance(m, dict)
        )
        out.append(_note(
            "part_not_modelled",
            f"This document draws a part that is NOT in the model ({where}): its page gave "
            "no buildable body. Select that page to read it on its own before quoting.",
            f"この文書には、モデルに含まれていない部品があります（{where}）。"
            "該当ページを選択して単独で読み込んでから見積もってください。",
        ))
    # A part nobody chose. Not answered by confirming the model -- the remedy is choosing
    # the part, and a selection re-reads the job with this record set False.
    if meta.get("multi_part_autoselected"):
        out.append(_note(
            "multi_part_autoselected",
            "Several parts are drawn on this sheet and nobody chose one; this model is the "
            "largest. Select the part you want before quoting.",
            "この図面には複数の部品が描かれており、部品が選択されていません。"
            "このモデルは最大の部品です。見積前に対象部品を選択してください。",
        ))
    return out


def evidence_summary(ir: dict[str, Any] | None) -> dict[str, Any]:
    """How much of this model rests on evidence, kept BESIDE the verify score.

    The verify score counts contradictions, so a reading that found almost nothing had
    nothing to contradict it and scored high -- 367 characters of OCR scored 0.9 where
    4000 scored 0.55 (L-018; audit 2026-09-24, K4). This is its complement: how much was
    read, and how many of the holes were located by the drawing rather than placed. It is
    RECORDED, not gated -- where to draw the line needs a measured run.
    """
    if not isinstance(ir, dict):
        return {}
    meta = ir.get("metadata") if isinstance(ir.get("metadata"), dict) else {}
    text = str(meta.get("ocr_text_full") or meta.get("ocr_text") or "")
    sources = meta.get("text_sources") if isinstance(meta.get("text_sources"), dict) else {}
    holes = [f for f in (ir.get("features") or [])
             if isinstance(f, dict) and f.get("kind") == "hole"]
    guessed = sum(1 for f in holes
                  if str(f.get("position_source") or "read") in LAID_OUT_POSITION_SOURCES)
    proposed = sum(1 for f in holes if str(f.get("position_source") or "") == "vlm_proposed")
    located = len(holes) - guessed - proposed
    text_part = min(1.0, len(text) / 1000.0)
    hole_part = (located / len(holes)) if holes else 1.0
    fabricated = len(meta.get("fabricated_dimensions") or [])
    notes = len(standing_notes(ir))
    score = round((text_part + hole_part + (0.0 if fabricated else 1.0)) / 3.0, 3)
    return {
        "text_chars": len(text),
        "ocr_chars": sources.get("ocr_chars"),
        "doc_lane_chars": sources.get("doc_lane_chars"),
        "holes": len(holes), "holes_located": located,
        "holes_laid_out": guessed, "holes_vlm_proposed": proposed,
        "fabricated_dimensions": fabricated,
        "standing_notes": notes,
        "evidence_score": score,
    }


def with_standing_notes(ir: dict[str, Any], clarify: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """``clarify`` plus whatever the record requires, without duplicating a code."""
    have = {str(c.get("code") or "") for c in clarify if isinstance(c, dict)}
    return list(clarify) + [n for n in standing_notes(ir) if n["code"] not in have]
