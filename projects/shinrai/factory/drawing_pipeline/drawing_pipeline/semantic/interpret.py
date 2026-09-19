"""Stage 5 INTERPRET — package in, features as id references out.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import re

from drawing_pipeline.evidence.provenance import drop_unresolvable, index as provenance_index
from drawing_pipeline.semantic.plugins import ask as plugin_ask
from drawing_pipeline.semantic.schema import FORBIDDEN
from drawing_pipeline.semantic.skills import bundle, load

DROP = {name: None for name in FORBIDDEN}
PAREN = re.compile(r"^\(.*\)$")
SKIP_PAGE_ROLES = frozenset({"cam_screenshot"})


def interpret(package, images=None, ask=None, plugin=None, **kwargs):
    pages = tuple((package or {}).get("pages") or ())
    ask_fn = {True: ask, False: plugin_ask}[ask is not None]
    idx = provenance_index(package or {})
    by_id = dict(images or ())
    skills = {name: load(name) for name in bundle()}
    rows = tuple(
        feat
        for page in pages
        for feat in _page_features(page, ask_fn, plugin, kwargs, by_id, package or {}, skills)
    )
    return drop_unresolvable(rows, idx)


def _page_features(page, ask_fn, plugin, kwargs, by_id, package, skills):
    return _PAGE_FEATURES[page.get("page_role") in SKIP_PAGE_ROLES](
        page, ask_fn, plugin, kwargs, by_id, package, skills
    )


def _skip_page(_page, _ask_fn, _plugin, _kwargs, _by_id, _package, _skills):
    return ()


def _ask_page(page, ask_fn, plugin, kwargs, by_id, package, skills):
    image = by_id.get(page.get("page_id")) or page.get("image_path")
    raw = ask_fn(page=page, package_page=page, package=package, skills=skills, plugin=plugin, image=image, **kwargs) or ()
    listed = _SEQ[type(raw)](raw)
    return tuple(_stamp(page, item) for item in listed)


def _from_dict(raw):
    return tuple(raw.get("features") or ())


_SEQ = {
    type(None): lambda _v: (),
    tuple: lambda v: v,
    list: lambda v: tuple(v),
    dict: _from_dict,
}
_PAGE_FEATURES = {True: _skip_page, False: _ask_page}


def _ocr_role(item):
    text = (item.get("original_text") or item.get("text") or "").strip()
    struck = bool(item.get("struck") or item.get("struck_through"))
    return {True: "struck", False: {True: "reference", False: None}[bool(PAREN.match(text))]}[struck]


def _stamp(page, item):
    cleaned = {key: value for key, value in (item or {}).items() if key not in DROP}
    refs = tuple(cleaned.get("linked_ocr") or ())
    ocr_by_id = {row["id"]: row for row in (page.get("ocr") or ()) if row.get("id")}
    roles = tuple(_ocr_role(ocr_by_id[ref]) for ref in refs if ref in ocr_by_id)
    picked = tuple(role for role in roles if role)
    role = _ROLE[len(picked) > 0](picked, cleaned.get("role"))
    return {
        **cleaned,
        "page_id": page.get("page_id"),
        "geometry_refs": tuple(cleaned.get("geometry_refs") or ()),
        "linked_ocr": refs,
        "role": role,
        "driving": role not in ("struck", "reference"),
    }


def _first(picked, _fallback):
    return picked[0]


def _none(_picked, fallback):
    return fallback


_ROLE = {True: _first, False: _none}
