"""The datum every v2 feature needs before it can be built — §4.2.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

v2 widens the feature vocabulary (counterbore, countersink, slot, pocket, thread,
pattern, fillet, chamfer …). Widening what the extractor may PROPOSE without widening
what the pipeline INSISTS ON knowing would be a straight loss: a counterbore with no
depth is not a counterbore, it is a word, and a word that reaches the emitter as a
realized feature is a hole of some depth nobody chose.

So each feature type declares the numbers it cannot be built without, and a missing one
becomes a clarify code naming exactly which datum is absent. That is the fail-closed
doctrine extended to the new vocabulary, not weakened by it: a feature is either
buildable, or it is a question with the operator's name on it.

The codes are new and ``clarify_policy`` treats an unrecognised code as HARD, so a
missing datum blocks quote-readiness by default. That is deliberate — the alternative
default is a solid that is confidently the wrong part.
"""
from __future__ import annotations

from typing import Any

from factory_kernel.ir import ClarifyItem

#: feature_type -> ((param, clarify_code, EN label, JA label), …)
#:
#: Only the datums the feature is MEANINGLESS without. A counterbore's angle is
#: optional (there is a standard); its depth is not. Being strict about the wrong
#: parameter turns every drawing into a questionnaire, which trains operators to click
#: through clarifies — a failure mode that costs more than the one it prevents.
FEATURE_DATUMS: dict[str, tuple[tuple[str, str, str, str], ...]] = {
    "counterbore": (
        ("thru_dia", "cbore_thru_dia", "through-hole diameter", "下穴径"),
        ("cbore_dia", "cbore_dia", "counterbore diameter", "ザグリ径"),
        ("cbore_depth", "cbore_depth", "counterbore depth", "ザグリ深さ"),
    ),
    "countersink": (
        ("thru_dia", "csk_thru_dia", "through-hole diameter", "下穴径"),
        ("csk_dia", "csk_dia", "countersink diameter", "皿径"),
    ),
    "slot": (
        ("length", "slot_length", "slot length", "長穴の長さ"),
        ("width", "slot_width", "slot width", "長穴の幅"),
    ),
    "obround": (
        ("length", "slot_length", "slot length", "長穴の長さ"),
        ("width", "slot_width", "slot width", "長穴の幅"),
    ),
    "pocket": (
        ("width", "pocket_width", "pocket width", "ポケット幅"),
        ("height", "pocket_height", "pocket depth across", "ポケット奥行"),
        ("depth", "pocket_depth", "pocket depth", "ポケット深さ"),
    ),
    "thread": (
        ("spec", "thread_spec", "thread specification (e.g. M8)", "ねじ仕様（例 M8）"),
    ),
    "pattern": (
        ("count", "pattern_count", "number of instances", "個数"),
    ),
    "hole_array": (
        ("count", "pattern_count", "number of instances", "個数"),
    ),
    "bolt_circle": (
        ("count", "pattern_count", "number of bolts", "ボルト本数"),
        ("pcd", "pattern_pcd", "bolt-circle diameter (P.C.D)", "ピッチ円直径"),
    ),
    "fillet": (
        ("radius", "fillet_radius", "fillet radius", "フィレット半径"),
    ),
    "chamfer": (
        ("size", "chamfer_size", "chamfer size", "面取り寸法"),
    ),
    "keyway": (
        ("width", "keyway_width", "keyway width", "キー溝幅"),
        ("depth", "keyway_depth", "keyway depth", "キー溝深さ"),
    ),
}

#: Synonyms the extractor and the drawing both use. Mapped rather than added to the
#: table so one feature does not need three rows; a missing datum must be reported
#: once, under one code, or the operator sees the same question twice.
_PARAM_ALIASES: dict[str, tuple[str, ...]] = {
    "spec": ("thread_spec", "designation"),
    "count": ("qty", "quantity", "n"),
    "pcd": ("bolt_circle_diameter", "circle_diameter"),
    "size": ("distance", "c", "leg"),
    "radius": ("r",),
    "thru_dia": ("through_dia", "drill_dia", "pilot_dia"),
}


def _has(params: dict[str, Any], name: str) -> bool:
    """Whether ``params`` carries a usable value for ``name`` or one of its aliases.

    A value is usable when it is a number or a non-empty string. ``0`` is NOT usable
    for a datum: a zero-depth counterbore is not a shallow counterbore, it is a value
    nobody read — and treating it as present is the same falsy-zero mistake §3.1 was
    about, arriving from the other direction.
    """
    for key in (name, *_PARAM_ALIASES.get(name, ())):
        value = params.get(key)
        if isinstance(value, bool):
            continue
        if isinstance(value, (int, float)):
            if value > 0:
                return True
            continue
        if isinstance(value, str) and value.strip():
            return True
    return False


def missing_datums(feature_type: str, params: dict[str, Any] | None) -> list[str]:
    """The clarify codes for the datums this feature is missing. Order is stable."""
    required = FEATURE_DATUMS.get((feature_type or "").strip().lower())
    if not required:
        return []
    params = params or {}
    return [code for name, code, _en, _ja in required if not _has(params, name)]


def datum_clarify(feature_type: str, feature_id: str, params: dict[str, Any] | None) -> list[ClarifyItem]:
    """Clarify items naming the exact datum, in both languages.

    The message names the FEATURE and the DATUM, because "counterbore incomplete" sends
    an operator back to the drawing to work out which of three numbers we mean.
    """
    required = FEATURE_DATUMS.get((feature_type or "").strip().lower())
    if not required:
        return []
    params = params or {}
    out: list[ClarifyItem] = []
    for name, code, en, ja in required:
        if _has(params, name):
            continue
        out.append(
            ClarifyItem(
                code=code,
                message_en=(
                    f"{feature_type} {feature_id}: {en} was not read from the drawing. "
                    "Enter it, or correct the feature."
                ),
                message_ja=(
                    f"{feature_type} {feature_id}：{ja}が図面から読み取れませんでした。"
                    "入力するか、特徴を修正してください。"
                ),
            )
        )
    return out
