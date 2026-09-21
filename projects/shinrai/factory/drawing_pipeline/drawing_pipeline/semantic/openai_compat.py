"""OpenAI-compatible vision transport for INTERPRET plugins.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Lazy HTTP. Empty URL is absence — an empty feature list, never a raised look.
Do not import this module from `drawing_pipeline/__init__.py`.
"""
from __future__ import annotations

import base64
import json
import os
from pathlib import Path

from drawing_pipeline.semantic.schema import schema as response_schema


class Truncated(RuntimeError):
    """The model stopped at its token limit, so the JSON it left behind is cut mid-value."""


# A decode that sticks repeats itself until it runs out of room, so the ONE second look
# moves off greedy instead of asking the same question the same way.
SECOND_LOOK = {"temperature": 0.2, "seed": 1}
DEFAULT_MAX_TOKENS = 4096


def ask(page=None, package_page=None, skills=(), spec=None, plugin=None, url="", model="", post=None, image=None, errors=None, package=None, **_kw):
    del plugin
    spec = spec or {}
    endpoint = url or os.environ.get(spec.get("url_env") or "", "") or spec.get("url") or ""
    chosen = model or os.environ.get(spec.get("model_env") or "", "") or spec.get("model") or ""
    page = page or {}
    picture = _pick((image, page.get("image_path"), page.get("rgb"), page.get("gray"), page.get("binary")))
    return _SEND[bool(endpoint)](endpoint, chosen, package_page or {}, skills, post, spec, picture, errors, package or {})


def _absent(_endpoint, _model, page, skills, _post, spec, image, errors, package):
    return _FALLBACK[bool(spec.get("fallback"))](spec, page, skills, image, errors, package)


def _no_fallback(_spec, _page, _skills, _image, _errors, _package):
    return ()


def _run_fallback(spec, page, skills, image, errors, package):
    from drawing_pipeline.semantic.plugins import ask as plugin_ask

    return plugin_ask(
        plugin=spec["fallback"],
        page=page,
        package_page=page,
        skills=skills,
        image=image,
        errors=errors,
        package=package,
    )


_FALLBACK = {True: _run_fallback, False: _no_fallback}


def _send(endpoint, model, package_page, skills, post, spec, image, errors, package):
    poster = post or _http_post
    body = {
        "model": model,
        "temperature": 0,
        "seed": 0,
        "max_tokens": _max_tokens(),
        "response_format": {"type": "json_schema", "json_schema": {"name": "interpret", "schema": response_schema()}},
        "messages": ({"role": "user", "content": _content(package_page, skills, image, package)},),
    }
    try:
        reply = _look_twice(poster, _endpoint(endpoint), body, spec, errors)
    except Exception as exc:
        (errors if errors is not None else []).append(_error_text(exc) or "http_error")
        return _FALLBACK[bool(spec.get("fallback"))](spec, package_page, skills, image, errors, package)
    return _features(reply)


def _max_tokens():
    # Without a ceiling a stuck decode runs to the end of the context. Measured on one
    # sample sheet: 322 generated tokens (4 s) for a good answer, 12,262 and 16,170
    # (165 s and 212 s) for a stuck one -- the same request, minutes apart.
    #
    # A misconfigured value must not take the whole lane down: this runs OUTSIDE _send's
    # try, so a raised ValueError here would fail every page instead of one call, and a
    # zero or negative ceiling would make the server refuse every request.
    return _POSITIVE[_stated() > 0](_stated())


def _stated():
    raw = (os.environ.get("FACTORY_VISION_MAX_TOKENS") or "").strip()
    try:
        return int(raw or DEFAULT_MAX_TOKENS)
    except ValueError:
        return 0


_POSITIVE = {True: lambda value: value, False: lambda _value: DEFAULT_MAX_TOKENS}


def _look_twice(poster, endpoint, body, spec, errors=None):
    # A second Truncated is not caught here: it reaches _send, is recorded, and the
    # fallback reads the page. A cut-off answer must never pass as "no features".
    try:
        return poster(endpoint, body, spec)
    except Truncated as cut:
        # Say so even when the retry works. A rescued page was NOT read greedily, and a
        # reader comparing two runs of the same drawing needs to know which one sampled.
        (errors if errors is not None else []).append(f"first look {cut}; re-asked once off greedy")
        return poster(endpoint, {**body, **SECOND_LOOK}, spec)


def _endpoint(url):
    base = str(url).rstrip("/")
    return {True: base, False: f"{base}/chat/completions"}[base.endswith("/chat/completions")]


def _content(package_page, skills, image, package):
    text = json.dumps({"page": _compact(package_page, package), "skills": skills})
    return ({"type": "text", "text": text},) + _IMG[_present(image)](image)


def _pick(candidates):
    picked = tuple(item for item in candidates if _present(item))
    return _PICK[len(picked) > 0](picked)


def _first(picked):
    return picked[0]


def _none(_picked):
    return None


_PICK = {True: _first, False: _none}


def _present(image):
    kind = {bytes: "bytes", bytearray: "bytes", str: "str", type(None): "none"}.get(type(image), "other")
    return _PRESENT[kind](image)


def _no(_image):
    return False


def _yes(_image):
    return True


def _str_present(image):
    return bool(image)


_PRESENT = {"none": _no, "str": _str_present, "bytes": _str_present, "other": _yes}


def _no_image(_image):
    return ()


def _with_image(image):
    try:
        raw = _KIND[_raw_kind(image)](image)
    except Exception:
        return ()
    return ({"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(raw).decode("ascii")}},)


def _raw_kind(image):
    array = hasattr(image, "shape") and hasattr(image, "tobytes")
    return {True: "bytes", False: {True: "array", False: "path"}[array]}[isinstance(image, (bytes, bytearray))]


def _from_bytes(image):
    return bytes(image)


def _from_path(image):
    return Path(image).read_bytes()


def _from_array(image):
    import cv2

    ok, buf = cv2.imencode(".png", image)
    return {True: buf.tobytes(), False: b""}[bool(ok)]


_KIND = {"bytes": _from_bytes, "array": _from_array, "path": _from_path}
_IMG = {True: _with_image, False: _no_image}


PAIRWISE = frozenset({"near", "inside"})


def _timeout(spec=None):
    spec = spec or {}
    stated = spec.get("timeout")
    env = os.environ.get("FACTORY_INTERPRET_TIMEOUT") or os.environ.get("FACTORY_VISION_TIMEOUT") or ""
    return float(stated if stated is not None else (env or 60))


def _error_text(exc):
    body = ""
    reader = getattr(exc, "read", None)
    raw = {True: lambda: reader(), False: lambda: b""}[callable(reader)]()
    body = {True: lambda: raw.decode("utf-8", "replace")[:300], False: lambda: ""}[bool(raw)]()
    return " ".join(part for part in (str(exc), body) if part)


def _compact(page, package):
    page_id = page.get("page_id")
    return {
        "page_id": page_id,
        "ocr": tuple({"id": item.get("id"), "text": item.get("original_text") or item.get("text")} for item in (page.get("ocr") or ())),
        "holes": tuple(_hole(item) for item in (page.get("holes") or ()) if item.get("id")),
        "geometry": {key: _ids(value) for key, value in (page.get("geometry") or {}).items()},
        "scale": {"px_per_mm": (page.get("scale") or {}).get("px_per_mm")},
        "spatial": tuple(_spatial(item) for item in (page.get("spatial") or ()) if item.get("type") not in PAIRWISE),
        "links": tuple(_link(item) for item in (page.get("links") or ())),
        "page_notes": page.get("page_notes") or (),
        "parts": tuple(
            {"id": item.get("id"), "page_id": item.get("page_id")}
            for item in (package.get("parts") or ())
            if item.get("id") and item.get("page_id") == page_id
        ),
    }


def _spatial(item):
    members = tuple(item.get("members") or item.get("geometry_refs") or ())
    return {"type": item.get("type"), "members": members}


def _link(item):
    return {
        "type": item.get("type"),
        "ocr_ref": item.get("ocr_ref"),
        "geometry_refs": tuple(item.get("geometry_refs") or ()),
        "linked_ocr": tuple(item.get("linked_ocr") or ()),
    }


def _hole(item):
    mm = item.get("diameter_mm")
    return {True: {"id": item.get("id"), "diameter_mm": mm}, False: {"id": item.get("id")}}[mm is not None]


def _ids(value):
    return _POOL[isinstance(value, (list, tuple))](value)


def _from_seq(value):
    return tuple({"id": item.get("id")} for item in value if isinstance(item, dict) and item.get("id"))


def _skip(_value):
    return ()


_POOL = {True: _from_seq, False: _skip}


def _features(reply):
    payload = reply if isinstance(reply, dict) else {}
    listed = payload.get("features")
    # Lazy on purpose: an eager `tuple(listed)` runs before the type check, so a
    # reply of {"features": null} raised instead of reading as "no features".
    return {True: tuple, False: _skip}[isinstance(listed, (list, tuple))](listed)


def _http_post(endpoint, body, spec):
    import urllib.request

    req = urllib.request.Request(
        endpoint,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", **(spec.get("headers") or {})},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=_timeout(spec)) as resp:
        raw = json.loads(resp.read().decode("utf-8"))
    choice = (raw.get("choices") or ({},))[0]
    content = ((choice.get("message") or {}).get("content")) or "{}"
    return _REPLY[choice.get("finish_reason") == "length"](content, raw)


def _parse_dict(content):
    return content


def _parse_text(content):
    try:
        return json.loads(content)
    except Exception:
        return {}


def _whole(content, _raw):
    return _PARSE.get(type(content), _parse_text)(content)


def _cut_short(_content, raw):
    # Parsing it would give {} and the page would read as "no features" with no error --
    # which is exactly how a 212-second runaway used to end.
    spent = (raw.get("usage") or {}).get("completion_tokens")
    raise Truncated(f"vision reply was cut off at the token limit ({spent} tokens generated); its JSON is incomplete")


_PARSE = {dict: _parse_dict, str: _parse_text}
_REPLY = {False: _whole, True: _cut_short}


_SEND = {True: _send, False: _absent}
