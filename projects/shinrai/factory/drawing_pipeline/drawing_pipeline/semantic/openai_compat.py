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

from drawing_pipeline.evidence.provenance import REFERENCEABLE
from drawing_pipeline.semantic.schema import schema as response_schema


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
    if post is None and not _plane_up(endpoint):
        (errors if errors is not None else []).append("vision_plane_down")
        return _FALLBACK[bool(spec.get("fallback"))](spec, package_page, skills, image, errors, package)
    body = {
        "model": model,
        "temperature": 0,
        "seed": 0,
        "response_format": {"type": "json_schema", "json_schema": {"name": "interpret", "schema": response_schema()}},
        "messages": ({"role": "user", "content": _content(package_page, skills, image, package)},),
    }
    reply, err = None, None
    for _attempt in (0, 1, 2):
        try:
            reply = poster(_endpoint(endpoint), body, spec)
            err = None
            break
        except Exception as exc:
            err = exc
            reply = None
    if err is not None:
        (errors if errors is not None else []).append(_error_text(err) or "http_error")
        return _FALLBACK[bool(spec.get("fallback"))](spec, package_page, skills, image, errors, package)
    return _features(reply)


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


def _plane_up(endpoint):
    import urllib.request

    base = str(endpoint).split("/chat/completions", 1)[0].rstrip("/")
    try:
        urllib.request.urlopen(f"{base}/models", timeout=8)
        return True
    except Exception:
        return False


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
    shape = _page_size(page)
    return {
        "page_id": page_id,
        "ocr": tuple({"id": item.get("id"), "text": item.get("original_text") or item.get("text")} for item in (page.get("ocr") or ())),
        "holes": tuple(_hole(item) for item in (page.get("holes") or ()) if item.get("id")),
        "geometry": {key: _ids(key, value, shape) for key, value in (page.get("geometry") or {}).items()},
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


#: The pools a feature can actually CITE — `provenance.REFERENCEABLE` plus
#: the outline rows. Only these are worth describing: a feature pointing
#: into any other pool is unresolvable by construction, so spending tokens
#: to describe one buys nothing.
DESCRIBED = frozenset(REFERENCEABLE + ("outline", "outlines"))


def _ids(key, value, shape):
    return _POOL[isinstance(value, (list, tuple))](key, value, shape)


def _from_seq(key, value, shape):
    """Id, size and normalised centre for what can be cited; bare id otherwise.

    IT WAS SENDING 417 IDENTITY-LESS IDS. `{"id": "h_004"}` tells a reader
    nothing about which circle that is, so citing one is guessing — and
    every wrong guess used to be DELETED by `drop_unresolvable`, which is
    how a lane that had read the sheet correctly left no trace of it.

    THE ASYMMETRY IS THE POINT AND IS NOT AN OVERSIGHT. A coarse normalised
    centre goes IN so the reader can tell one circle from another; §7.3
    still refuses to let a coordinate come back OUT, because the model's
    own boxes scored IoU≈0 on this stack. Being shown where something is
    is not the same as being believed about where it is."""
    describe = _DESCRIBE[key in DESCRIBED]
    return tuple(describe(item, shape) for item in value if isinstance(item, dict) and item.get("id"))


def _skip(_key, _value, _shape):
    return ()


_POOL = {True: _from_seq, False: _skip}


def _bare(item, _shape):
    return {"id": item.get("id")}


def _described(item, shape):
    return {"id": item.get("id"), **_size_of(item), **_at(item, shape)}


_DESCRIBE = {True: _described, False: _bare}


def _page_size(page):
    stated = page.get("page_size")
    return _SHAPE[isinstance(stated, (list, tuple)) and len(stated) == 2](stated)


def _shape_of(stated):
    pair = tuple(_number(value) for value in stated)
    return _PAIR[all(value is not None and value > 0 for value in pair)](pair)


_SHAPE = {True: _shape_of, False: lambda _stated: None}
_PAIR = {True: lambda pair: pair, False: lambda _pair: None}


def _number(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _pairs(item, keys):
    values = tuple(_number(item.get(key)) for key in keys)
    return _PAIR[all(value is not None for value in values)](values)


def _diameter(item, key):
    """A circle's size is its DIAMETER. The pools store a radius."""
    value = _number(item.get(key))
    return _PAIR[value is not None]((value, value))


def _size_of(item):
    """Millimetres when the scale resolved, pixels when it did not.

    Never both and never unlabelled: a bare `[9.0, 9.0]` that might be
    either is a number nobody downstream can rank."""
    mm = _diameter(item, "diameter_mm") or _pairs(item, ("width_mm", "height_mm"))
    px = (
        _twice(_diameter(item, "radius_px"))
        or _pairs(item, ("width_px", "height_px"))
        or _pairs(item, ("width_px", "length_px"))
        or _box_size(item.get("bbox"))
    )
    return _SIZE[mm is not None](mm, px)


def _twice(pair):
    return _PAIR[pair is not None](tuple(2.0 * value for value in pair or ()))


def _mm_size(mm, _px):
    return {"size_mm": tuple(round(value, 1) for value in mm)}


def _px_size(_mm, px):
    return _PX_SIZE[px is not None](px)


_SIZE = {True: _mm_size, False: _px_size}
_PX_SIZE = {True: lambda px: {"size_px": tuple(round(value, 1) for value in px)}, False: lambda _px: {}}


def _corners(box):
    """The four numbers of a bbox, or None. Never a partial box."""
    listed = _BOX4[isinstance(box, (list, tuple)) and len(box) == 4](box)
    return _PAIR[listed is not None and all(value is not None for value in listed or ())](listed)


_BOX4 = {True: lambda box: tuple(_number(value) for value in box), False: lambda _box: None}


def _box_size(box):
    corners = _corners(box)
    return _FROM_BOX[corners is not None](corners, lambda c: (c[2] - c[0], c[3] - c[1]))


def _box_centre(box):
    corners = _corners(box)
    return _FROM_BOX[corners is not None](corners, lambda c: ((c[0] + c[2]) / 2.0, (c[1] + c[3]) / 2.0))


_FROM_BOX = {True: lambda corners, fn: fn(corners), False: lambda _c, _fn: None}


def _centre_of(item):
    stated = item.get("center")
    listed = _CENTRE2[isinstance(stated, (list, tuple)) and len(stated) == 2](stated)
    return listed or _box_centre(item.get("bbox"))


def _centre2(stated):
    pair = tuple(_number(value) for value in stated)
    return _PAIR[all(value is not None for value in pair)](pair)


_CENTRE2 = {True: _centre2, False: lambda _stated: None}


def _at(item, shape):
    centre = _centre_of(item)
    return _AT[centre is not None and shape is not None](centre, shape)


def _normalised(centre, shape):
    return {"at": (round(centre[0] / shape[0], 3), round(centre[1] / shape[1], 3))}


_AT = {True: _normalised, False: lambda _c, _s: {}}


def _features(reply):
    payload = reply if isinstance(reply, dict) else {}
    listed = payload.get("features")
    return {True: tuple(listed), False: ()}[isinstance(listed, (list, tuple))]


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
    content = (((raw.get("choices") or ({},))[0].get("message") or {}).get("content")) or "{}"
    return _PARSE.get(type(content), _parse_text)(content)


def _parse_dict(content):
    return content


def _parse_text(content):
    try:
        return json.loads(content)
    except Exception:
        return {}


_PARSE = {dict: _parse_dict, str: _parse_text}


_SEND = {True: _send, False: _absent}
