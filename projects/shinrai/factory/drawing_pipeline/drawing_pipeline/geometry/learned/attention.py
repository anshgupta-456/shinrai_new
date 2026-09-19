"""§6.1.2 attention — one fixed pass. The model says look here. Fits own the number.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

`look` asks the vision URL for missing/spurious bboxes. A down URL, a
garbled JSON, or a measurement key in the reply is the empty set or a
stripped hint — never a number. `apply` then crops and re-measures.
A flagged spurious feature is re-measured, never deleted.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

DROP = frozenset(
    {
        "model_radius",
        "model_center",
        "model_box",
        "diameter_mm",
        "radius_mm",
        "px_per_mm",
        "center",
        "radius",
        "diameter",
        "residual",
    }
)

ENV_URLS = ("FACTORY_QWEN9B_VL_URL", "SHINRAI_FACTORY_VISION_URL")


def _endpoint(url):
    listed = tuple(os.environ.get(key) for key in ENV_URLS)
    found = tuple(filter(None, (url,) + listed))
    return (found + (None,))[0]


def _payload(overlay, _image):
    return {
        "model": os.environ.get("FACTORY_QWEN9B_VL_MODEL", "qwen"),
        "temperature": 0,
        "messages": [
            {
                "role": "user",
                "content": (
                    "Return JSON {\"missing\": [{\"bbox\": [x0,y0,x1,y1]}], "
                    "\"spurious\": [{\"id\": \"...\", \"bbox\": [x0,y0,x1,y1]}]}. "
                    "No measurements. Overlay: " + json.dumps(list(overlay))
                ),
            }
        ],
    }


def _http_post(url, payload):
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url, data=body, headers={"Content-Type": "application/json"}, method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError, ValueError):
        return None


def _send(sender, url, payload):
    try:
        return sender(url, payload)
    except Exception:
        return None


def _from_text(text):
    start = text.find("{")
    end = text.rfind("}")
    blob = {True: text[start : end + 1], False: "{}"}[start >= 0 and end > start]
    try:
        parsed = json.loads(blob)
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _content(raw):
    return raw["choices"][0]["message"]["content"]


def _identity(raw):
    return raw


def _shape(raw):
    return {True: "hints", False: {True: "openai", False: "empty"}["choices" in raw]}[
        "missing" in raw or "spurious" in raw
    ]


_OPENAI = {"hints": _identity, "openai": lambda raw: _from_text(_content(raw)), "empty": lambda _raw: {}}


def _as_dict(raw):
    return {True: lambda r: _OPENAI[_shape(r)](r), False: lambda r: _from_text(str(r))}[
        isinstance(raw, dict)
    ](raw)


def _hint(item, reason):
    kept = {key: value for key, value in item.items() if key not in DROP}
    return {**kept, "reason": reason, "bbox": tuple(item["bbox"])}


def _skip(_item, _reason):
    return None


_ITEM = {True: _hint, False: _skip}


def _items(rows, reason):
    return tuple(filter(None, (_ITEM["bbox" in item](item, reason) for item in tuple(rows or ()))))


def _hints(raw):
    data = _as_dict(raw)
    return _items(data.get("missing"), "missing") + _items(data.get("spurious"), "spurious")


def _safe_hints(raw):
    try:
        return _hints(raw)
    except (KeyError, TypeError, IndexError, ValueError, json.JSONDecodeError):
        return ()


_HAVE = {True: _safe_hints, False: lambda _raw: ()}


def look(*, overlay=(), image=None, url=None, post=None):
    endpoint = _endpoint(url)
    sender = post or {True: _http_post, False: None}[endpoint is not None]
    raw = _send(sender, endpoint or "", _payload(overlay, image)) if sender is not None else None
    return _HAVE[raw is not None](raw)


def propose(*, hints=(), weights=None, **_discarded):
    del weights
    return tuple(hints)


def _missing(hint, measure_crop):
    return tuple(measure_crop(hint))


def _spurious(hint, measure_crop):
    return tuple(measure_crop(hint))


REASONS = {
    "missing": _missing,
    "spurious": _spurious,
}


def apply(*, hints=(), existing=(), measure_crop=lambda _hint: ()):
    missing = tuple(filter(lambda hint: hint.get("reason") == "missing", hints))
    spurious = tuple(filter(lambda hint: hint.get("reason") == "spurious", hints))
    new = tuple(item for hint in missing for item in _missing(hint, measure_crop))
    remeasured = tuple(item for hint in spurious for item in _spurious(hint, measure_crop))
    yield_of = {True: lambda n, d: n / d, False: lambda n, d: 0.0}
    return {
        "hints": tuple(hints),
        "new": new,
        "remeasured": remeasured,
        "existing": tuple(existing),
        "attention_yield": yield_of[len(missing) > 0](len(new), max(len(missing), 1)),
    }
