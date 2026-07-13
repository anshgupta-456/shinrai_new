"""pipeline/prediction.py — parse + validate a model's EUD/SketchIR output.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Pure helpers (raise ``ValueError`` on bad input) so the vision stage can turn a
parse/validation failure into a ``JSON_ERROR`` — *distinct* from a wrong-but-valid
prediction (the v1 W2 bug). Kept dependency-free; the strict jsonschema path is an
opt-in upgrade for a later phase.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL)
_GEOMETRY_CONTAINERS = ("entities", "features", "ops")


def extract_json(text: str) -> Any:
    """Best-effort JSON extraction from a model response (handles ```json fences and
    leading/trailing prose). Raises ``ValueError`` when no JSON object is present —
    which the caller maps to ``JSON_ERROR``."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError("empty model output")
    s = text.strip()
    fence = _FENCE.search(s)
    if fence:
        s = fence.group(1).strip()
    start = s.find("{")
    if start < 0:
        raise ValueError("no JSON object found in model output")
    # fast path
    try:
        return json.loads(s[start:])
    except json.JSONDecodeError:
        pass
    # brace-balance to the matching close, tolerating trailing text
    depth = 0
    for i in range(start, len(s)):
        if s[i] == "{":
            depth += 1
        elif s[i] == "}":
            depth -= 1
            if depth == 0:
                try:
                    return json.loads(s[start:i + 1])
                except json.JSONDecodeError:
                    break
    raise ValueError("model output was not valid JSON")


def validate_sketchir_envelope(obj: Any) -> None:
    """Shape check aligned with schemas/sketchir.schema.json. Raises ``ValueError``
    (→ ``JSON_ERROR``) when the object can't be a SketchIR/EUD prediction. Validates
    STRUCTURE, not correctness — a well-formed but wrong answer is not an error."""
    if not isinstance(obj, dict):
        raise ValueError("prediction is not a JSON object")
    containers = [k for k in _GEOMETRY_CONTAINERS if isinstance(obj.get(k), list)]
    if not containers:
        raise ValueError("no geometry container (entities/features/ops) present")
    for i, ent in enumerate(obj.get("entities") or []):
        if not isinstance(ent, dict) or "kind" not in ent:
            raise ValueError(f"entities[{i}] is not an object with a 'kind'")


def load_prediction(path: Path) -> dict[str, Any]:
    """Read + validate a pre-emitted prediction file. Raises ``FileNotFoundError``
    (→ SKIPPED) or ``ValueError`` (→ JSON_ERROR)."""
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(str(p))
    try:
        obj = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"prediction not valid JSON: {exc}") from exc
    validate_sketchir_envelope(obj)
    return obj
