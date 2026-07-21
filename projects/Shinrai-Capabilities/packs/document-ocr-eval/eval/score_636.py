from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass
from typing import Any

MAX_OCR_CHARS = 262_144
FIELD_IDS = (
    "geometry_kind",
    "material",
    "overall_length",
    "leg_a",
    "leg_b",
    "thickness",
    "top_hole_quantity",
    "top_hole_diameter",
    "vertical_hole_quantity",
    "vertical_hole_diameter",
    "longitudinal_stations",
    "top_bend_offset",
    "vertical_bend_offset",
    "total_hole_count",
)

GROUND_TRUTH = {
    "geometry": {"kind": "l_angle_v1", "length": 2400, "leg_a": 40, "leg_b": 80, "thickness": 6},
    "material": "SUS304 2B",
    "top_holes": {"count": 6, "diameter": 5, "stations": [100, 540, 980, 1420, 1860, 2300], "offset": 30},
    "vertical_holes": {"count": 6, "diameter": 12, "stations": [100, 540, 980, 1420, 1860, 2300], "offset": 60},
}


class ScoreError(ValueError):
    pass


def ground_truth_digest() -> str:
    raw = json.dumps(GROUND_TRUTH, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def _strict_regions(raw: str) -> int:
    if len(raw) > 4096:
        raise ScoreError("grounding token is oversized")
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ScoreError("grounding token is not strict JSON") from exc
    if isinstance(parsed, list) and len(parsed) == 4 and all(isinstance(value, (int, float)) and not isinstance(value, bool) for value in parsed):
        parsed = [parsed]
    if not isinstance(parsed, list) or len(parsed) > 64:
        raise ScoreError("grounding token is not a bounded region list")
    for region in parsed:
        if not isinstance(region, list) or len(region) != 4:
            raise ScoreError("grounding region shape is invalid")
        if any(isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 1000 for value in region):
            raise ScoreError("grounding region coordinate is invalid")
        x1, y1, x2, y2 = region
        if x2 < x1 or y2 < y1:
            raise ScoreError("grounding region is inverted")
    return len(parsed)


def normalize_ocr_output(raw: str) -> tuple[str, int]:
    if not isinstance(raw, str) or not raw or len(raw) > MAX_OCR_CHARS:
        raise ScoreError("OCR output is empty or oversized")
    if raw.count("<|det|>") != raw.count("<|/det|>"):
        raise ScoreError("grounding tokens are unbalanced")
    if raw.count("<|ref|>") != raw.count("<|/ref|>"):
        raise ScoreError("reference tokens are unbalanced")

    region_count = 0

    def replace_detection(match: re.Match[str]) -> str:
        nonlocal region_count
        region_count += _strict_regions(match.group(1).strip())
        return " "

    clean = re.sub(r"<\|det\|>(.*?)<\|/det\|>", replace_detection, raw, flags=re.DOTALL)
    if "<|det|>" in clean or "<|/det|>" in clean:
        raise ScoreError("grounding token was not fully consumed")
    clean = clean.replace("<|ref|>", "").replace("<|/ref|>", "")
    clean = unicodedata.normalize("NFKC", clean)
    clean = clean.translate(str.maketrans({"Φ": "φ", "Ø": "φ", "⌀": "φ", "•": " ", "·": " ", "–": "-", "—": "-"}))
    clean = re.sub(r"[\t\r ]+", " ", clean)
    clean = re.sub(r"\n{3,}", "\n\n", clean).strip()
    if not clean:
        raise ScoreError("OCR output contains no text")
    return clean, region_count


def _has_number(text: str, value: int) -> bool:
    return re.search(rf"(?<![0-9.]){value}(?:\.0+)?(?![0-9.])", text, flags=re.IGNORECASE) is not None


def _contexts(text: str, labels: str, radius: int = 220) -> str:
    chunks: list[str] = []
    for match in re.finditer(labels, text, flags=re.IGNORECASE):
        chunks.append(text[max(0, match.start() - 30):min(len(text), match.end() + radius)])
    return "\n".join(chunks)


def _face_contexts(text: str, labels: str, stop_labels: str, radius: int = 420) -> str:
    chunks: list[str] = []
    for match in re.finditer(labels, text, flags=re.IGNORECASE):
        end = min(len(text), match.end() + radius)
        stop = re.search(stop_labels, text[match.end():end], flags=re.IGNORECASE)
        if stop is not None:
            end = match.end() + stop.start()
        chunks.append(text[match.start():end])
    return "\n".join(chunks)


def _diameter_quantity(context: str, diameter: int, quantity: int) -> bool:
    if not context:
        return False
    diameter_token = rf"(?:φ\s*{diameter}|{diameter}\s*φ)"
    quantity_token = rf"(?:x|×|-)\s*{quantity}(?!\d)"
    reverse = rf"(?<!\d){quantity}\s*(?:x|×|-)\s*(?:φ\s*{diameter}|{diameter}\s*φ)"
    return re.search(rf"{diameter_token}\s*{quantity_token}", context, flags=re.IGNORECASE) is not None or re.search(reverse, context, flags=re.IGNORECASE) is not None


def _hole_conflict(context: str, expected_diameter: int, expected_quantity: int) -> bool:
    if not context:
        return False
    diameters = [int(float(value)) for value in re.findall(r"φ\s*(\d+(?:\.\d+)?)", context, flags=re.IGNORECASE) if float(value).is_integer()]
    quantities = [int(value) for value in re.findall(r"(?:x|×|-)\s*(\d+)(?!\d)", context, flags=re.IGNORECASE)]
    return bool(diameters and expected_diameter not in diameters) or bool(quantities and expected_quantity not in quantities)


def _labelled_value(text: str, labels: str) -> list[float]:
    values = []
    for match in re.finditer(rf"(?:{labels})[^0-9]{{0,28}}(\d+(?:\.\d+)?)", text, flags=re.IGNORECASE):
        values.append(float(match.group(1)))
    return values


@dataclass(frozen=True)
class FieldResult:
    field_id: str
    matched: bool
    conflict: bool

    def public(self) -> dict[str, Any]:
        return {"field_id": self.field_id, "matched": self.matched, "conflict": self.conflict}


def score_636(raw: str) -> dict[str, Any]:
    text, region_count = normalize_ocr_output(raw)
    upper = text.upper()
    top_labels = r"\btop\b|\bhorizontal\b|\bupper\b|上面|水平面|上側"
    vertical_labels = r"\bvertical\b|\bupright\b|\bweb\b|垂直面|立面|縦面"
    top_context = _face_contexts(text, top_labels, vertical_labels)
    vertical_context = _face_contexts(text, vertical_labels, top_labels)

    length_values = _labelled_value(text, r"overall\s+length|length|全長|長さ")
    thickness_values = _labelled_value(text, r"thickness|plate\s+thickness|板厚|厚さ|t\s*=")
    leg_pair = re.search(r"(?<!\d)40(?:\.0+)?\s*(?:x|×)\s*80(?:\.0+)?(?!\d)", text, flags=re.IGNORECASE)
    geometry_match = re.search(r"\bL[- ]?ANGLE\b|L形鋼|アングル", upper, flags=re.IGNORECASE) is not None or leg_pair is not None
    material_match = re.search(r"SUS\s*304", upper) is not None and re.search(r"(?<![A-Z0-9])2\s*B(?![A-Z0-9])", upper) is not None
    top_pattern = _diameter_quantity(top_context, 5, 6)
    vertical_pattern = _diameter_quantity(vertical_context, 12, 6)

    compact_numbers = re.sub(r"[^0-9]+", " ", text).strip()
    station_positions = re.search(r"(?<!\d)100\s+540\s+980\s+1420\s+1860\s+2300(?!\d)", compact_numbers) is not None
    station_chain = re.search(r"(?<!\d)100\s+440\s+440\s+440\s+440\s+440\s+100(?!\d)", compact_numbers) is not None
    stations_match = station_positions or station_chain

    top_offset_context = _contexts(top_context, r"offset(?:\s+from\s+bend)?|bend\s+offset|曲げ(?:基準)?(?:から)?|オフセット", 100)
    vertical_offset_context = _contexts(vertical_context, r"offset(?:\s+from\s+bend)?|bend\s+offset|曲げ(?:基準)?(?:から)?|オフセット", 100)
    top_offset = _has_number(top_offset_context, 30)
    vertical_offset = _has_number(vertical_offset_context, 60)

    results = [
        FieldResult("geometry_kind", geometry_match, False),
        FieldResult("material", material_match, False),
        FieldResult("overall_length", _has_number(text, 2400), bool(length_values and 2400.0 not in length_values)),
        FieldResult("leg_a", _has_number(text, 40), bool(leg_pair is None and _labelled_value(text, r"leg\s*a|脚\s*A|上面幅") and 40.0 not in _labelled_value(text, r"leg\s*a|脚\s*A|上面幅"))),
        FieldResult("leg_b", _has_number(text, 80), bool(leg_pair is None and _labelled_value(text, r"leg\s*b|脚\s*B|垂直幅") and 80.0 not in _labelled_value(text, r"leg\s*b|脚\s*B|垂直幅"))),
        FieldResult("thickness", bool(re.search(r"(?:\bt\s*=\s*|thickness[^0-9]{0,20}|板厚[^0-9]{0,20}|厚さ[^0-9]{0,20})6(?:\.0+)?(?!\d)", text, flags=re.IGNORECASE)), bool(thickness_values and 6.0 not in thickness_values)),
        FieldResult("top_hole_quantity", top_pattern, _hole_conflict(top_context, 5, 6)),
        FieldResult("top_hole_diameter", top_pattern, _hole_conflict(top_context, 5, 6)),
        FieldResult("vertical_hole_quantity", vertical_pattern, _hole_conflict(vertical_context, 12, 6)),
        FieldResult("vertical_hole_diameter", vertical_pattern, _hole_conflict(vertical_context, 12, 6)),
        FieldResult("longitudinal_stations", stations_match, False),
        FieldResult("top_bend_offset", top_offset, False),
        FieldResult("vertical_bend_offset", vertical_offset, False),
        FieldResult("total_hole_count", top_pattern and vertical_pattern, False),
    ]
    if tuple(result.field_id for result in results) != FIELD_IDS:
        raise AssertionError("critical field inventory drifted")
    matched = sum(result.matched for result in results)
    conflicts = sum(result.conflict for result in results)
    passed = matched == len(results) and conflicts == 0
    return {
        "passed": passed,
        "score": matched / len(results),
        "matched_fields": matched,
        "total_fields": len(results),
        "conflict_count": conflicts,
        "grounding_region_count": region_count,
        "field_results": [result.public() for result in results],
    }
