"""CPU INTERPRET look. Named skill functions. No accelerator, no HTTP.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

The default vision plugin is a POST. When that plane is not connected,
this row reads the Stage 4 package and cites ids. It never writes a
coordinate and never invents a geometry id.
"""
from __future__ import annotations

import re

from drawing_pipeline.ir.relationships import PAIRWISE_TYPES
from drawing_pipeline.semantic.skills import bundle

PATTERN = re.compile(r"(\d+)\s*[-x×X]\s*[φΦ⌀Øø]")
PHI = re.compile(r"[φΦ⌀Øø]|穴")
PAREN = re.compile(r"^\(.*\)$")
NUM = re.compile(r"\d")
STRUCK = ("struck", "struck_through")

MARKERS = {
    "chamfers": (re.compile(r"面取り|[CcＣｃ]\s*\d+"), "chamfer"),
    "slots": (re.compile(r"長穴|obround", re.I), "slot"),
    "fillets": (re.compile(r"(?<![φΦ⌀Øø])R\s*\d"), "fillet"),
    "counterbores": (re.compile(r"座ぐり|counterbore", re.I), "counterbore"),
    "countersinks": (re.compile(r"皿|countersink", re.I), "countersink"),
    "threads": (re.compile(r"\bM\s*\d"), "thread"),
    "tolerances": (re.compile(r"H\d|js\d|ISO\s*2768"), "tolerance"),
    "views": (re.compile(r"第三角法|矢視"), "view"),
    "manufacturing": (re.compile(r"レーザー|曲げ"), "manufacturing"),
    "welding": (re.compile(r"溶接"), "weld"),
    "title_block": (re.compile(r"材質|図番|部品名称|尺度"), "title_block"),
    "handedness": (re.compile(r"勝手違い"), "handedness"),
    "flat_pattern": (re.compile(r"展開"), "flat_pattern"),
}


def ask(package_page=None, package=None, **_kw):
    page = package_page or {}
    pkg = package or {}
    return tuple(feat for name in bundle() for feat in SKILLS[name](page, pkg)) + _outlines(page, pkg)


def _text(item):
    return (item.get("normalized_text") or item.get("original_text") or item.get("text") or "").strip()


def _as_id(item):
    return _AS_ID.get(type(item), _no_id)(item)


def _from_str(item):
    return item


def _from_dict(item):
    return item.get("id")


def _no_id(_item):
    return None


_AS_ID = {str: _from_str, dict: _from_dict}


def _refs(rows):
    return tuple(ref for item in rows or () for ref in (_as_id(item),) if ref)


def _ids(rows):
    return _refs(rows)


def _cite_geom(page):
    holes = _ids(page.get("holes") or ())
    outlines = _ids(_outline_rows(page))
    return {True: holes, False: {True: outlines[:1], False: ()}[len(outlines) > 0]}[len(holes) == 1]


def _outline_rows(page):
    geom = page.get("geometry") or {}
    listed = tuple(geom.get("outlines") or ())
    single = geom.get("outline")
    return {True: listed, False: {True: (single,), False: ()}[isinstance(single, dict)]}[len(listed) > 0]


def _outlines(page, _package):
    return tuple(_feat("outline", (oid,), ()) for oid in _ids(_outline_rows(page)))


def _feat(feature_type, geometry_refs, linked_ocr, count=None, role=None):
    row = {
        "feature_type": feature_type,
        "geometry_refs": _refs(geometry_refs),
        "linked_ocr": _refs(linked_ocr),
    }
    return {
        **row,
        **_OPT[count is not None]("count", count),
        **_OPT[role is not None]("role", role),
    }


def _with_opt(key, value):
    return {key: value}


def _no_opt(_key, _value):
    return {}


_OPT = {True: _with_opt, False: _no_opt}


ROLE_PARAMS = (
    ("width_mm", "width"),
    ("height_mm", "height"),
    ("thickness_mm", "thickness"),
)


def _sku_cad_extraction(page, _package):
    outlines = _outline_rows(page)
    picked = {True: lambda: outlines[0], False: lambda: {}}[len(outlines) > 0]()
    oid = picked.get("id")
    return {True: lambda: _sku_dims(picked, oid, page.get("ocr") or ()), False: lambda: ()}[bool(oid)]()


def _sku_dims(outline, oid, ocr):
    return tuple(
        _feat("dimension", (oid,), _match_ocr(ocr, outline.get(key)), role=role)
        for key, role in ROLE_PARAMS
        if outline.get(key) is not None
    )


def _match_ocr(ocr, value):
    token = _NUM_TOKEN[value is not None](value)
    hits = tuple(item["id"] for item in ocr if item.get("id") and token and token in _digits(_text(item)))
    return {True: lambda: hits[:1], False: lambda: ()}[len(hits) > 0]()


def _token(value):
    number = float(value)
    return {True: lambda: str(int(number)), False: lambda: str(number)}[number == int(number)]()


def _no_token(_value):
    return ""


_NUM_TOKEN = {True: _token, False: _no_token}


def _digits(text):
    return "".join(ch for ch in (text or "") if ch.isdigit() or ch == ".")


def _none(_page, _package):
    return ()


def _has_pattern(page):
    return any(PATTERN.search(_text(item)) for item in page.get("ocr") or ())


def _hole_patterns(page, _package):
    callouts = tuple(item for item in page.get("ocr") or () if PATTERN.search(_text(item)))
    holes = _ids(page.get("holes") or ())
    spatial = tuple(
        item
        for item in page.get("spatial") or ()
        if item.get("type") in ("same_radius", "rectangular_arrangement")
    )
    return tuple(_one_pattern(item, holes, spatial) for item in callouts)


def _one_pattern(ocr, holes, spatial):
    n = int(PATTERN.search(_text(ocr)).group(1))
    grouped = tuple(tuple(item.get("members") or ()) for item in spatial if len(tuple(item.get("members") or ())) == n)
    cited = {True: lambda: grouped[0], False: lambda: holes}[len(grouped) > 0]()
    return _feat("hole_pattern", cited, (ocr["id"],), count=n)


def _holes(page, _package):
    return _HOLES[_has_pattern(page)](page)


def _skip_holes(_page):
    return ()


def _each_hole(page):
    ocr = tuple(
        item
        for item in page.get("ocr") or ()
        if PHI.search(_text(item)) and not PATTERN.search(_text(item))
    )
    texts = _ids(ocr)
    holes = _ids(page.get("holes") or ())
    return _HOLE_EMIT[bool(texts)](holes, texts)


def _no_phi(_holes, _texts):
    return ()


def _with_phi(holes, texts):
    return {True: lambda: tuple(_feat("hole", (hid,), texts) for hid in holes), False: lambda: (_feat("hole", (), texts),)}[len(holes) > 0]()


def _handwriting(page, _package):
    rows = tuple(
        item
        for item in page.get("ocr") or ()
        if any(item.get(flag) for flag in STRUCK) or item.get("handwritten")
    )
    return tuple(_hand_row(item, page) for item in rows)


def _hand_row(item, page):
    kind = {True: "dimension", False: "correction"}[any(item.get(flag) for flag in STRUCK)]
    return _feat(kind, _cite_geom(page), (item["id"],))


def _reference_dimensions(page, _package):
    rows = tuple(item for item in page.get("ocr") or () if PAREN.match(_text(item)))
    return tuple(_feat("dimension", _cite_geom(page), (item["id"],)) for item in rows)


def _dimensions(page, _package):
    rows = tuple(item for item in page.get("ocr") or () if _plain_dim(item))
    return tuple(_feat("dimension", _cite_geom(page), (item["id"],)) for item in rows)


def _plain_dim(item):
    text = _text(item)
    claimed = any(item.get(flag) for flag in STRUCK) or item.get("handwritten") or bool(PAREN.match(text))
    tagged = bool(PATTERN.search(text) or PHI.search(text) or MARKERS["chamfers"][0].search(text))
    return bool(NUM.search(text)) and not claimed and not tagged


def _relationships(page, _package):
    return tuple(
        _feat(item.get("type") or "relationship", tuple(item.get("members") or ()), ())
        for item in page.get("spatial") or ()
        if item.get("members") and (item.get("type") or "") not in PAIRWISE_TYPES
    )


def _from_marker(name):
    pattern, feature_type = MARKERS[name]

    def emit(page, _package):
        rows = tuple(item for item in page.get("ocr") or () if pattern.search(_text(item)))
        return tuple(_feat(feature_type, _cite_geom(page), (item["id"],)) for item in rows)

    return emit


_HOLES = {True: _skip_holes, False: _each_hole}
_HOLE_EMIT = {True: _with_phi, False: _no_phi}

SPECIAL = {
    "sku_cad_extraction": _sku_cad_extraction,
    "hole_patterns": _hole_patterns,
    "holes": _holes,
    "handwriting": _handwriting,
    "reference_dimensions": _reference_dimensions,
    "dimensions": _dimensions,
    "relationships": _relationships,
    **{name: _from_marker(name) for name in MARKERS},
}

SKILLS = {name: SPECIAL.get(name, _none) for name in bundle()}


#: §6.5 names the rectangular cutout and the edge scallop beside the obround
#: slot, and §6 has no skill of their own for them — `slots` is the APERTURE
#: skill. Each keeps its own feature_type; coordinates stay in the evidence.
APERTURES = (("slots", "slot"), ("cutouts", "cutout"), ("scallops", "semicircular_notch"))


def _apertures(page, _package):
    geom = page.get("geometry") or {}
    return tuple(
        _feat(kind, (item["id"],), ())
        for key, kind in APERTURES
        for item in (geom.get(key) or ())
        if item.get("id")
    )


SPECIAL["slots"] = _apertures
SKILLS["slots"] = _apertures
