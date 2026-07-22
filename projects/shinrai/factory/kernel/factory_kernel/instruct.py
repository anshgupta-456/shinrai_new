"""Sketch copilot — classify operator instructions vs source, patch SketchIR with provenance.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import copy
import re
from datetime import datetime, timezone
from typing import Any, Literal

ProvenanceKind = Literal["source_correction", "operator_addition"]


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def source_corpus(ir: dict[str, Any], spec_text: dict[str, str] | None = None) -> str:
    """All text we treat as 'the original drawing/source'."""
    meta = ir.get("metadata") if isinstance(ir.get("metadata"), dict) else {}
    parts: list[str] = []
    for key in ("document_context_text", "ocr_text", "source_labels"):
        val = meta.get(key)
        if val:
            parts.append(str(val))
    if spec_text:
        for key in ("en", "ja", "text"):
            val = spec_text.get(key)
            if val:
                parts.append(str(val))
    for dim in ir.get("dimensions") or []:
        if isinstance(dim, dict) and dim.get("value") is not None:
            parts.append(f"{dim.get('id', 'dim')}={dim.get('value')}")
    return "\n".join(parts)


def value_in_source(value: float, corpus: str) -> bool:
    if not corpus.strip():
        return False
    candidates: list[str] = []
    if value == int(value):
        candidates.append(str(int(value)))
    candidates.append(f"{value:g}")
    iv = int(value) if value == int(value) else None
    if iv is not None:
        candidates.extend(
            [
                f"φ{iv}",
                f"φ {iv}",
                f"Ø{iv}",
                f"ø{iv}",
                f"φ{iv}",
                f"d={iv}",
                f"t={iv}",
                f"厚={iv}",
                f"厚{iv}",
            ]
        )
    low = corpus.lower()
    return any(c.lower() in low for c in candidates)


def _append_provenance(
    ir: dict[str, Any],
    *,
    kind: ProvenanceKind,
    field: str,
    instruction: str,
    from_value: Any,
    to_value: Any,
    confirmed: bool,
) -> None:
    meta = ir.setdefault("metadata", {})
    if not isinstance(meta, dict):
        return
    notes = meta.setdefault("provenance", [])
    if not isinstance(notes, list):
        notes = []
        meta["provenance"] = notes
    notes.append(
        {
            "at": _now_iso(),
            "kind": kind,
            "field": field,
            "from": from_value,
            "to": to_value,
            "instruction": instruction.strip()[:500],
            "confirmed": confirmed,
        }
    )


def _first_rect(ir: dict[str, Any]) -> dict[str, Any] | None:
    for ent in ir.get("entities") or []:
        if isinstance(ent, dict) and ent.get("kind") == "rect":
            return ent
    return None


def _first_circle(ir: dict[str, Any]) -> dict[str, Any] | None:
    for ent in ir.get("entities") or []:
        if isinstance(ent, dict) and ent.get("kind") == "circle":
            return ent
    return None


def _first_hole(ir: dict[str, Any]) -> dict[str, Any] | None:
    for feat in ir.get("features") or []:
        if isinstance(feat, dict) and feat.get("kind") == "hole":
            return feat
    return None


def _first_extrude(ir: dict[str, Any]) -> dict[str, Any] | None:
    for op in ir.get("ops") or []:
        if isinstance(op, dict) and op.get("kind") == "extrude":
            return op
    return None


def _sync_dimension(ir: dict[str, Any], target_suffix: str, value: float) -> None:
    """Best-effort sync dimensions[] when entity field changes."""
    for dim in ir.get("dimensions") or []:
        if not isinstance(dim, dict):
            continue
        target = str(dim.get("target") or "")
        if target.endswith(target_suffix) or target_suffix in target:
            dim["value"] = value


def _parse_changes(instruction: str) -> list[tuple[str, float]]:
    """Return list of (field_key, new_value). field_key ∈ width|height|hole_d|extrude_h|disk_d."""
    text = instruction.strip()
    low = text.lower()
    found: list[tuple[str, float]] = []

    def num(patterns: list[str]) -> float | None:
        for pat in patterns:
            m = re.search(pat, text, re.IGNORECASE)
            if m:
                return float(m.group(1))
        return None

    if re.search(r"\b(width|w\b|幅)", low):
        v = num([r"(?:width|w)\s*(?:to|=|→|:)?\s*(\d+(?:\.\d+)?)", r"幅\s*(\d+(?:\.\d+)?)"])
        if v is not None:
            found.append(("width", v))
    if re.search(r"\b(height|h\b|高さ)", low):
        v = num([r"(?:height|h)\s*(?:to|=|→|:)?\s*(\d+(?:\.\d+)?)", r"高さ\s*(\d+(?:\.\d+)?)"])
        if v is not None:
            found.append(("height", v))
    if re.search(r"(hole|穴|φ|ø|diameter|dia|直径)", low, re.IGNORECASE):
        v = num(
            [
                r"(?:hole|穴).*?(?:φ|ø|diameter|dia|直径)\s*(\d+(?:\.\d+)?)",
                r"(?:φ|ø)\s*(\d+(?:\.\d+)?)",
                r"(?:diameter|dia)\s*(\d+(?:\.\d+)?)",
            ]
        )
        if v is not None:
            found.append(("hole_d", v))
    if re.search(r"(thickness|thick|extrude|t=|厚|高さ\s*\d+\s*mm\s*extrude)", low):
        v = num(
            [
                r"(?:thickness|thick|extrude|t)\s*(?:=|:|to)?\s*(\d+(?:\.\d+)?)",
                r"t\s*=\s*(\d+(?:\.\d+)?)",
                r"厚\s*[=:]?\s*(\d+(?:\.\d+)?)",
            ]
        )
        if v is not None:
            found.append(("extrude_h", v))
    if re.search(r"(disk|circle|円|φ\s*\d+\s*mm)", low) and not any(k == "hole_d" for k, _ in found):
        v = num([r"(?:disk|circle|円).*?(?:φ|ø)\s*(\d+(?:\.\d+)?)", r"(?:φ|ø)\s*(\d+(?:\.\d+)?)\s*mm"])
        if v is not None:
            found.append(("disk_d", v))

    # Fallback: bare "make it 100mm" with one number
    if not found:
        m = re.search(r"(\d+(?:\.\d+)?)\s*(?:mm|ミリ)?", text)
        if m:
            v = float(m.group(1))
            if "穴" in text or "hole" in low:
                found.append(("hole_d", v))
            elif "厚" in text or "thick" in low:
                found.append(("extrude_h", v))
            elif "幅" in text or "width" in low:
                found.append(("width", v))
            elif "高" in text or "height" in low:
                found.append(("height", v))

    return found


def apply_field(ir: dict[str, Any], field_key: str, value: float) -> tuple[str, Any, Any] | None:
    """Mutate ir; return (field_label, old, new) or None if unsupported."""
    if field_key == "width":
        rect = _first_rect(ir)
        if not rect:
            return None
        old = rect.get("width")
        rect["width"] = value
        _sync_dimension(ir, ".w", value)
        return ("plate.width", old, value)
    if field_key == "height":
        rect = _first_rect(ir)
        if not rect:
            return None
        old = rect.get("height")
        rect["height"] = value
        _sync_dimension(ir, ".h", value)
        return ("plate.height", old, value)
    if field_key == "hole_d":
        hole = _first_hole(ir)
        if not hole:
            return None
        old = hole.get("diameter")
        hole["diameter"] = value
        _sync_dimension(ir, hole.get("id", "hole"), value)
        return (f"hole.{hole.get('id', 'h1')}.diameter", old, value)
    if field_key == "extrude_h":
        op = _first_extrude(ir)
        if not op:
            return None
        old = op.get("height")
        op["height"] = value
        return ("extrude.height", old, value)
    if field_key == "disk_d":
        circ = _first_circle(ir)
        if not circ:
            return None
        old = circ.get("diameter")
        circ["diameter"] = value
        _sync_dimension(ir, circ.get("id", "disk"), value)
        return (f"disk.{circ.get('id', 'disk')}.diameter", old, value)
    return None


def plan_instruction(
    instruction: str,
    ir: dict[str, Any],
    *,
    spec_text: dict[str, str] | None = None,
    locale: str = "en",
    confirm: bool = False,
) -> dict[str, Any]:
    """Plan or apply an operator instruction against SketchIR + source corpus."""
    if not instruction.strip():
        return {
            "status": "error",
            "message_en": "Empty instruction.",
            "message_ja": "指示が空です。",
        }
    if not ir:
        return {
            "status": "error",
            "message_en": "No design loaded — upload a sketch or run a sample first.",
            "message_ja": "設計が未読込です。スケッチをアップロードするかサンプルを実行してください。",
        }

    changes = _parse_changes(instruction)
    if not changes:
        return {
            "status": "unhandled",
            "message_en": "Could not parse a dimension change. Try: “Set hole diameter to 12 mm” or “Make thickness 8”.",
            "message_ja": "寸法変更を解析できませんでした。例:「穴径を12mmに」「厚さを8mmに」。",
        }

    corpus = source_corpus(ir, spec_text)
    pending: list[dict[str, Any]] = []
    applied: list[dict[str, Any]] = []

    for field_key, new_val in changes:
        trial = copy.deepcopy(ir)
        applied_field = apply_field(trial, field_key, new_val)
        if not applied_field:
            continue
        field_label, old_val, to_val = applied_field
        in_source = value_in_source(float(to_val), corpus)
        old_in_source = value_in_source(float(old_val), corpus) if old_val is not None else False

        if in_source and not old_in_source:
            kind: ProvenanceKind = "source_correction"
            needs_confirm = False
        elif in_source and old_in_source and float(old_val) != float(to_val):
            kind = "source_correction"
            needs_confirm = False
        elif not in_source and old_in_source:
            kind = "operator_addition"
            needs_confirm = True
        elif not in_source and not old_in_source:
            kind = "operator_addition"
            needs_confirm = True
        else:
            kind = "source_correction"
            needs_confirm = False

        entry = {
            "field": field_label,
            "field_key": field_key,
            "kind": kind,
            "from": old_val,
            "to": to_val,
            "needs_confirm": needs_confirm,
        }
        if needs_confirm and not confirm:
            pending.append(entry)
        else:
            applied.append(entry)

    if pending and not confirm:
        first = pending[0]
        if first["kind"] == "operator_addition":
            msg_en = (
                f"Drawing source does not show {first['to']} for {first['field']} "
                f"(current model: {first['from']}). Apply as your addition?"
            )
            msg_ja = (
                f"原図に {first['field']}={first['to']} は見当たりません（現在: {first['from']}）。"
                f"追記として適用しますか？"
            )
        else:
            msg_en = f"Confirm change {first['field']}: {first['from']} → {first['to']}?"
            msg_ja = f"{first['field']} を {first['from']} → {first['to']} に変更しますか？"
        return {
            "status": "confirm_required",
            "message_en": msg_en,
            "message_ja": msg_ja,
            "pending": pending,
            "instruction": instruction.strip(),
        }

    if not applied:
        return {
            "status": "unhandled",
            "message_en": "No applicable fields on this design for that instruction.",
            "message_ja": "この設計に適用できる項目がありません。",
        }

    out_ir = copy.deepcopy(ir)
    for entry in applied:
        apply_field(out_ir, entry["field_key"], float(entry["to"]))
        _append_provenance(
            out_ir,
            kind=entry["kind"],
            field=entry["field"],
            instruction=instruction,
            from_value=entry["from"],
            to_value=entry["to"],
            confirmed=entry.get("needs_confirm", False) or confirm,
        )

    kinds = {e["kind"] for e in applied}
    if "operator_addition" in kinds:
        msg_en = f"Applied {len(applied)} change(s) and noted operator addition(s)."
        msg_ja = f"{len(applied)} 件適用し、追記として記録しました。"
    else:
        msg_en = f"Corrected {len(applied)} value(s) from source."
        msg_ja = f"原図に合わせ {len(applied)} 件修正しました。"

    return {
        "status": "apply",
        "message_en": msg_en,
        "message_ja": msg_ja,
        "applied": applied,
        "ir": out_ir,
    }
