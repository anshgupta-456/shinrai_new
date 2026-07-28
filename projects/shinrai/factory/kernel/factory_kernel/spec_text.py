"""Deterministic spec text from SketchIR — deck Step 4 (指示情報テキスト書き出し).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

from factory_kernel.ir import SketchIR
from factory_kernel.resolve import resolve


def build_spec_text(
    ir: SketchIR,
    *,
    email_context: str = "",
    locale: str = "ja",
) -> dict[str, str]:
    """Build editable JA/EN spec blocks from resolved geometry + optional mail context."""
    model = resolve(ir)
    units = model.units
    lines_ja: list[str] = []
    lines_en: list[str] = []

    if email_context.strip():
        lines_ja.append(f"【メール指示】\n{email_context.strip()}")
        lines_en.append(f"[Email instructions]\n{email_context.strip()}")

    lines_ja.append(f"【図面仕様】単位: {units}")
    lines_en.append(f"[Drawing spec] Units: {units}")

    for r in model.rects:
        lines_ja.append(f"・平板 {r.id}: 幅 {r.width} {units} × 高さ {r.height} {units}")
        lines_en.append(f"· Plate {r.id}: {r.width} × {r.height} {units}")

    for c in model.circles:
        lines_ja.append(f"・円 {c.id}: 直径 {c.diameter} {units}")
        lines_en.append(f"· Circle {c.id}: Ø{c.diameter} {units}")

    for p in model.polygons:
        lines_ja.append(f"・ポリゴン {p.id}: {len(p.points)} 点プロファイル")
        lines_en.append(f"· Polygon {p.id}: {len(p.points)}-point profile")

    for h in model.holes:
        lines_ja.append(f"・穴 {h.id}: 直径 {h.diameter} {units} @ ({h.cx}, {h.cy})")
        lines_en.append(f"· Hole {h.id}: Ø{h.diameter} {units} @ ({h.cx}, {h.cy})")

    for cut in model.cutouts:
        lines_ja.append(f"・角穴 {cut.id}: {cut.width} × {cut.height} {units} @ ({cut.x}, {cut.y})")
        lines_en.append(f"· Cutout {cut.id}: {cut.width} × {cut.height} {units} @ ({cut.x}, {cut.y})")

    for sf in model.semantic_features:
        params = ", ".join(f"{k}={v}" for k, v in (sf.params or {}).items())
        detail = f" — {params}" if params else ""
        review_ja = "" if sf.realized else "（要確認）"
        review_en = "" if sf.realized else " (review)"
        lines_ja.append(f"・加工特徴 {sf.id}: {sf.feature_type}{detail}{review_ja}")
        lines_en.append(f"· Feature {sf.id}: {sf.feature_type}{detail}{review_en}")

    if model.extrude_height is not None and model.extrude_profile:
        lines_ja.append(f"・押し出し {model.extrude_profile}: 高さ {model.extrude_height} {units}")
        lines_en.append(f"· Extrude {model.extrude_profile}: height {model.extrude_height} {units}")
    elif model.revolve_profile:
        ang = model.revolve_angle or 360
        lines_ja.append(f"・回転体 {model.revolve_profile}: {ang}°")
        lines_en.append(f"· Revolve {model.revolve_profile}: {ang}°")

    for dim in ir.dimensions:
        label = dim.target
        if dim.type == "diameter":
            lines_ja.append(f"・寸法 {dim.id}: Ø{dim.value} {units} → {label}")
            lines_en.append(f"· Dim {dim.id}: Ø{dim.value} {units} → {label}")
        elif dim.type == "dimension":
            dt = getattr(dim, "dim_type", "") or "dimension"
            unit_sym = "°" if dt == "angular" else f" {units}"
            lines_ja.append(f"・寸法 {dim.id}（{dt}）: {dim.value}{unit_sym} → {label}")
            lines_en.append(f"· Dim {dim.id} ({dt}): {dim.value}{unit_sym} → {label}")
        else:
            lines_ja.append(f"・寸法 {dim.id}: {dim.value} {units} → {label}")
            lines_en.append(f"· Dim {dim.id}: {dim.value} {units} → {label}")

    for rel in ir.relationships:
        members = ", ".join(rel.members)
        lines_ja.append(f"・関係 {rel.type}: {members}")
        lines_en.append(f"· Relationship {rel.type}: {members}")

    mfg = ir.manufacturing
    mfg_fields_ja: list[str] = []
    mfg_fields_en: list[str] = []
    if mfg.material:
        mfg_fields_ja.append(f"材質 {mfg.material}")
        mfg_fields_en.append(f"Material {mfg.material}")
    if mfg.surface_finish:
        mfg_fields_ja.append(f"表面処理 {mfg.surface_finish}")
        mfg_fields_en.append(f"Finish {mfg.surface_finish}")
    if mfg.tolerance:
        mfg_fields_ja.append(f"公差 {mfg.tolerance}")
        mfg_fields_en.append(f"Tolerance {mfg.tolerance}")
    if mfg.heat_treatment:
        mfg_fields_ja.append(f"熱処理 {mfg.heat_treatment}")
        mfg_fields_en.append(f"Heat treatment {mfg.heat_treatment}")
    if mfg.thread_specs:
        mfg_fields_ja.append(f"ねじ {', '.join(mfg.thread_specs)}")
        mfg_fields_en.append(f"Threads {', '.join(mfg.thread_specs)}")
    if mfg.gdt:
        mfg_fields_ja.append(f"幾何公差 {', '.join(mfg.gdt)}")
        mfg_fields_en.append(f"GD&T {', '.join(mfg.gdt)}")
    if mfg.revision:
        mfg_fields_ja.append(f"改訂 {mfg.revision}")
        mfg_fields_en.append(f"Rev {mfg.revision}")
    if mfg_fields_ja:
        lines_ja.append("【製造情報】" + " / ".join(mfg_fields_ja))
        lines_en.append("[Manufacturing] " + " / ".join(mfg_fields_en))

    text_ja = "\n".join(lines_ja)
    text_en = "\n".join(lines_en)
    primary = text_ja if locale.startswith("ja") else text_en
    return {"ja": text_ja, "en": text_en, "text": primary}
