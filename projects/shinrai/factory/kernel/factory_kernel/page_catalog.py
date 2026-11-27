"""A page of a fax is a part, unless the pages agree they are views of one.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

WHY. Everything downstream of extraction treats an IR as ONE part, and the extractor was
being handed every page of a document at once. On a multi-page RFQ that produces a part
built from two different parts' dimensions.

MEASURED 2026-09-07 through the product API, whole PDFs:

* `easy_drawing_1` is sheets 1/6 and 6/6 of a six-part quotation — an a flange and a
  a flange. Fed both, the job came back `holes_off_plate` with a fragmented solid at
  51.7 % dimensional error. Fed either page ALONE, each reads exactly right.
* `normaldrawing_2` is five parts over two pages. Fed both, its gauge came back 2.0 where
  the pages state t1.6 and t3.2.

Per page the corpus scores 6 of 7 at 0.00 % on the envelope; through the API on whole
documents, 2 of 5. The difference is entirely this.

THE TEST IS THE DRAWING'S, NOT A PREFERENCE. Two pages that state the SAME overall
dimensions are two views of one part and belong together — a front view and a section, the
plan and the elevation. Two pages that state DIFFERENT overalls are different parts, and
nothing is gained by averaging them. So this compares what each page says its part
measures, and splits only when they disagree.

WHAT IT WILL NOT DO. Mash every page into one extractor pass — measured (`easy_drawing_1`,
`normaldrawing_2`): that fragments dimensions. Each disagreeing page is extracted ALONE
and the solids are placed side by side. The operator can still lock to one page
(`page-02`) or split into child jobs; the default is to model every page, not to drop
two of three (Metalman FAX 452-260702, 2026-09-13).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Sequence

from .document_context import score_page_for_drawing

#: Two pages' overalls agree within this fraction — the same part, seen twice.
AGREE_TOL = 0.02
#: A number smaller than this is a feature, not a part's overall.
MIN_OVERALL_MM = 20.0
#: How many of a page's largest numbers stand for "what this page's part measures".
TOP_N = 3
#: Gap between two pages' solids when they sit in one model.
PAGE_GAP_MM = 20.0
#: How each page's text is labelled when the pages' readings are joined, so a reader of
#: the combined document can still tell which part a callout belongs to.
PAGE_TEXT_MARK = "[page {page}]\n"
PAGE_TEXT_JOIN = "\n\n"
#: How much of the joined document's text is carried forward. Everything downstream
#: re-reads `metadata.ocr_text`, so this is the whole document as far as those readers
#: are concerned.
PAGE_TEXT_CAP = 4000


def _fair_share(pages: list[str], cap: int) -> list[str]:
    """Trim ``pages`` to fit ``cap`` characters TOGETHER, giving each page a share.

    Truncating the concatenation instead spends the budget first-come-first-served, so
    the pages at the front decide how much room is left for the rest -- and on a sheet
    with enough parts, there is none.

    MEASURED 2026-09-14 on 452-260702-100-KS-452: once page 1 split into two parts, its
    two crops filled all 4000 characters and pages 2 and 3 -- the `t3.2 Z曲げ` and
    `t3.2 L曲げ` pages carrying the bend word, the gauge and the hole callouts --
    contributed nothing at all.

    A page needing less than its share donates the remainder to the pages needing more,
    so short pages are never trimmed and the room is never reserved for text that does
    not exist.
    """
    if not pages:
        return []
    if sum(len(t) for t in pages) <= cap:
        return list(pages)
    out: list[str] = [""] * len(pages)
    remaining = max(0, cap)
    left = len(pages)
    # Shortest first: each page takes at most an even share of what is still free, so
    # whatever the short ones leave behind widens the share for the ones after them.
    for i in sorted(range(len(pages)), key=lambda i: len(pages[i])):
        take = min(len(pages[i]), remaining // left)
        out[i] = pages[i][:take]
        remaining -= take
        left -= 1
    return out

_NUM = re.compile(r"(?<![\d.])(\d{1,5}(?:\.\d{1,2})?)(?![\d.])")
_PAGE_PART = re.compile(r"^page-(\d{2,})([a-z]?)$")
_ID_KEYS = ("id", "profile", "top_profile", "parent")


@dataclass(frozen=True)
class PageEntry:
    """One page of a document, and what it says its part measures."""

    page: int                       # 1-based
    score: float                    # how much drawing this page carries
    overalls: tuple[float, ...]     # its largest plausible dimensions, descending
    text: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "page": self.page,
            "score": round(self.score, 2),
            "overalls": [round(v, 2) for v in self.overalls],
        }


def _all_numbers(text: str) -> tuple[float, ...]:
    # Through the SHARED stripper, so "what digits are not geometry" is answered in one
    # place. Measured 2026-09-07: both of easy_drawing_1's sheets say `SUS304`, so 304 was
    # each page's largest number and the two pages "agreed" on a 304 mm part — which made
    # a six-part quotation look like one part drawn twice.
    from .merge import strip_commercial_tokens

    try:
        text = strip_commercial_tokens(text or "")
    except Exception:  # noqa: BLE001
        text = text or ""
    vals: set[float] = set()
    for m in _NUM.finditer(text or ""):
        try:
            v = float(m.group(1))
        except ValueError:
            continue
        if MIN_OVERALL_MM <= v <= 20_000:
            vals.add(v)
    return tuple(sorted(vals, reverse=True))


def _overalls(text: str) -> tuple[float, ...]:
    """The largest plausible dimensions on a page, for a caller with only one page."""
    return _all_numbers(text)[:TOP_N]


def _agree(a: Sequence[float], b: Sequence[float]) -> bool:
    """Do two pages state the same part's size?

    Their largest dimension is the part's overall on both, so comparing THAT is the test;
    comparing whole sets would call two pages different because one also dimensions a
    hole. Pages with nothing large enough to be an overall abstain by agreeing — an
    unreadable page is not evidence of a second part.
    """
    if not a or not b:
        return True
    return abs(a[0] - b[0]) <= AGREE_TOL * max(a[0], b[0])


def build_page_catalog(page_texts: Sequence[str]) -> list[PageEntry]:
    """One entry per page, with what it says its part measures. Never raises.

    A number on EVERY page is the letterhead, not the part. Measured 2026-09-07:
    easy_drawing_1's two sheets share a footer whose fax number the OCR returns as a bare
    `4729` — no `TEL` prefix to anchor a strip on, because the tokens come back split —
    so 4729 was the largest number on both pages and the sheets "agreed" on a 4729 mm
    part. The phone number, the order number and the date are common to the whole
    document by construction; the part's dimensions are not.

    Two pages of ONE part lose their shared dimensions to the same rule and come back
    with nothing to compare, which `_agree` reads as agreement — the right answer.
    """
    texts = list(page_texts or [])
    per_page = [set(_all_numbers(t or "")) for t in texts]
    common: set[float] = set()
    if len(per_page) >= 2:
        common = set.intersection(*per_page) if all(per_page) else set()
    out: list[PageEntry] = []
    for i, text in enumerate(texts):
        try:
            kept = sorted(per_page[i] - common, reverse=True)[:TOP_N]
            out.append(PageEntry(
                page=i + 1,
                score=float(score_page_for_drawing(text or "")),
                overalls=tuple(kept),
                text=text or "",
            ))
        except Exception:  # noqa: BLE001
            out.append(PageEntry(page=i + 1, score=0.0, overalls=(), text=text or ""))
    return out


def extents_agree(a: Sequence[float] | None, b: Sequence[float] | None) -> bool:
    """Do two pages' READ extents describe the same part? A page nobody could read
    abstains rather than voting for a second part."""
    if not a or not b:
        return True
    pa, pb = sorted(a, reverse=True), sorted(b, reverse=True)
    n = min(len(pa), len(pb))
    return all(
        abs(pa[i] - pb[i]) <= AGREE_TOL * max(pa[i], pb[i], 1e-9) for i in range(n)
    )


def pages_are_one_part(
    catalog: Sequence[PageEntry],
    extents: Sequence[Sequence[float] | None] | None = None,
) -> bool:
    """Are these pages views of ONE part?

    ``extents`` is each page's overall size as a READER returned it, and it is the
    answer when supplied. Text statistics cannot do this job: a letterhead number is
    common to every page exactly as a shared overall is, so dropping what the pages have
    in common removes a two-view part's own dimensions along with the fax number, and
    keeping it lets the fax number decide. Measured 2026-09-07 on easy_drawing_1, both
    ways were wrong — the first called two different flanges one part, the second called
    a plan and its section two parts.

    Without extents this falls back to the text comparison, which is honest about being
    a heuristic: it errs toward ONE part, so a document it cannot read stays whole.
    """
    if extents is not None:
        stated = [e for e in extents if e]
        if len(stated) < 2:
            return True
        return all(extents_agree(stated[0], e) for e in stated[1:])
    stated = [p for p in catalog if p.overalls]
    if len(stated) < 2:
        return True
    first = stated[0].overalls
    return all(_agree(first, p.overalls) for p in stated[1:])


def choose_page(catalog: Sequence[PageEntry]) -> PageEntry | None:
    """The page to model: the one carrying the most drawing, earliest on a tie.

    Not "the largest part" — that is the rule for parts drawn side by side on ONE sheet,
    where size says which is the sheet's subject. Across pages the document's own order
    says it, and a cover sheet loses on score rather than on size.

    Below the drawing threshold the scores are noise: a MAIL SHEET fax whose
    handwriting OCR missed φ scored 0.0 / 0.5 / 0.0 and the 0.5 won, so page 2's
    L was modelled against the page 1 plates the operator was looking at
    (Metalman FAX 452-260702, 2026-09-13). Document order is the answer then.
    """
    if not catalog:
        return None
    from .document_context import FORM_GEOMETRY_SCORE_MIN

    if all(p.score < FORM_GEOMETRY_SCORE_MIN for p in catalog):
        return min(catalog, key=lambda p: p.page)
    return max(catalog, key=lambda p: (p.score, -p.page))


def page_part_id(page: int, index: int = 0) -> str:
    """``page-01``, and ``page-01b`` for the SECOND part drawn on that page.

    The suffix mirrors the entity prefixes `combine_page_irs` already assigns (`p1_`,
    `p1b_`), so the part list and the entities can be read against each other. Without
    it, a page drawing two parts offered the same id twice and one of them could not be
    selected at all -- MEASURED 2026-09-14 on 452-260702-100-KS-452.
    """
    suffix = "" if index <= 0 else chr(ord("a") + int(index))
    return f"page-{int(page):02d}{suffix}"


def page_from_part_id(part_id: str | None) -> int | None:
    """``page-02`` → 2, ``page-01b`` → 1. A circled-numeral ``part-01`` is not a page
    lock. The suffix names WHICH part on the page; the lock is the page, because a page
    is what re-running a selection can narrow to."""
    if not part_id:
        return None
    m = _PAGE_PART.fullmatch(str(part_id).strip())
    return int(m.group(1)) if m else None


def part_index_from_id(part_id: str | None) -> int:
    """``page-01`` → 0, ``page-01b`` → 1: which of the parts drawn on that page."""
    m = _PAGE_PART.fullmatch(str(part_id or "").strip())
    if not m or not m.group(2):
        return 0
    return ord(m.group(2)) - ord("a")


def parts_from_pages(
    catalog: Sequence[PageEntry],
    extents: Sequence[Sequence[float] | None] | None = None,
) -> list[dict[str, Any]]:
    """One catalog entry per page when the pages are different parts; else none.

    Empty when the pages agree they are views of one part — those stay one job,
    one extractor pass. Disagreeing pages are the operator's part picker.
    """
    if len(catalog) < 2 or pages_are_one_part(catalog, extents):
        return []
    out: list[dict[str, Any]] = []
    for p in catalog:
        overall = " × ".join(
            f"{v:g}" for v in (p.overalls[:2] if p.overalls else ())
        )
        label = f"p{p.page}" + (f" {overall}" if overall else "")
        excerpt = " ".join((p.text or "").split())[:120]
        out.append({
            "id": page_part_id(p.page),
            "label": label,
            "page": p.page,
            "bbox": None,
            "ocr_excerpt": excerpt,
        })
    return out


def _x_span(entities: Sequence[dict[str, Any]]) -> tuple[float, float]:
    xs: list[float] = []
    for e in entities:
        if not isinstance(e, dict):
            continue
        try:
            kind = str(e.get("kind") or "").lower()
            if kind == "rect":
                x = float((e.get("corner") or [0.0, 0.0])[0])
                w = float(e.get("width") or 0)
                if w > 0:
                    xs.extend((x, x + w))
            elif kind == "circle":
                cx = float((e.get("center") or [0.0, 0.0])[0])
                d = float(e.get("diameter") or 0)
                if d > 0:
                    xs.extend((cx - d / 2, cx + d / 2))
            else:
                pts = e.get("points") or e.get("path") or []
                if isinstance(pts, list):
                    for p in pts:
                        if isinstance(p, (list, tuple)) and len(p) >= 2:
                            xs.append(float(p[0]))
                corner = e.get("corner")
                if isinstance(corner, (list, tuple)) and len(corner) >= 2:
                    xs.append(float(corner[0]))
                    w = float(e.get("width") or 0)
                    if w > 0:
                        xs.append(float(corner[0]) + w)
                center = e.get("center")
                if isinstance(center, (list, tuple)) and len(center) >= 2:
                    xs.append(float(center[0]))
                # A PATH carries `start` and segment end points, never `points`. Without them a part
                # that became a rounded path measured as zero wide and the next part was placed on it.
                start = e.get("start")
                if isinstance(start, (list, tuple)) and len(start) >= 2:
                    xs.append(float(start[0]))
                for seg in e.get("segments") or []:
                    to = seg.get("to") if isinstance(seg, dict) else None
                    if isinstance(to, (list, tuple)) and len(to) >= 2:
                        xs.append(float(to[0]))
        except (TypeError, ValueError, IndexError):
            continue
    if not xs:
        return (0.0, 0.0)
    return (min(xs), max(xs))


def _dedupe_ring(points: Sequence[Any]) -> list[list[float]]:
    """CadQuery polyline refuses a zero-length edge; a collapsed L had two
    identical vertices in a row (Metalman page 3, 2026-09-13)."""
    out: list[list[float]] = []
    for p in points or []:
        if not isinstance(p, (list, tuple)) or len(p) < 2:
            continue
        try:
            xy = [float(p[0]), float(p[1])]
        except (TypeError, ValueError):
            continue
        if not out or abs(xy[0] - out[-1][0]) > 1e-6 or abs(xy[1] - out[-1][1]) > 1e-6:
            out.append(xy)
    if len(out) >= 2 and abs(out[0][0] - out[-1][0]) <= 1e-6 and abs(out[0][1] - out[-1][1]) <= 1e-6:
        out.pop()
    return out


def _shift_xy(value: Any, dx: float) -> Any:
    if isinstance(value, (list, tuple)) and len(value) >= 2:
        try:
            return [float(value[0]) + dx, float(value[1])]
        except (TypeError, ValueError):
            return value
    return value


def _shift_geom(item: dict[str, Any], dx: float) -> dict[str, Any]:
    out = dict(item)
    if abs(dx) >= 1e-12:
        for k in ("corner", "center", "start", "end", "to", "p1", "p2", "mid"):
            if k in out:
                out[k] = _shift_xy(out[k], dx)
        for k in ("points", "path"):
            pts = out.get(k)
            if isinstance(pts, list):
                out[k] = [_shift_xy(p, dx) for p in pts]
        segs = out.get("segments")
        if isinstance(segs, list):
            out["segments"] = [
                _shift_geom(s, dx) if isinstance(s, dict) else s for s in segs
            ]
        bbox = out.get("bbox")
        if isinstance(bbox, list) and len(bbox) >= 4:
            try:
                out["bbox"] = [
                    float(bbox[0]) + dx, float(bbox[1]),
                    float(bbox[2]) + dx, float(bbox[3]),
                    *bbox[4:],
                ]
            except (TypeError, ValueError):
                pass
    pts = out.get("points")
    if isinstance(pts, list) and str(out.get("kind") or "").lower() == "polygon":
        out["points"] = _dedupe_ring(pts)
    return out


def _prefix_ref(value: str, prefix: str) -> str:
    if not value:
        return value
    # EVERY ID A TARGET NAMES MOVES WITH ITS PAGE. A pitch between two holes arrives as
    # `h1,h2`; prefixing the string once made it `p1_h1,h2`, naming a `p1_h1` that exists
    # and an `h2` that no longer does -- so verify counted a hole the reader never
    # skipped. MEASURED 2026-09-25 on a customer sheet: six modelled features against
    # a false "~8 called out", `feature_count_underfit`, review_required.
    if "," in value:
        return ",".join(
            _prefix_ref(part.strip(), prefix) if part.strip() else part
            for part in value.split(",")
        )
    if "." in value:
        head, _, rest = value.partition(".")
        return f"{prefix}{head}.{rest}"
    return f"{prefix}{value}"


def _rewrite_ids(item: dict[str, Any], prefix: str) -> dict[str, Any]:
    out = dict(item)
    for k in _ID_KEYS:
        v = out.get(k)
        if isinstance(v, str) and v:
            out[k] = f"{prefix}{v}"
    target = out.get("target")
    if isinstance(target, str) and target:
        out["target"] = _prefix_ref(target, prefix)
    ids = out.get("entity_ids")
    if isinstance(ids, list):
        out["entity_ids"] = [
            f"{prefix}{x}" if isinstance(x, str) and x else x for x in ids
        ]
    return out


#: The dimension properties that ARE an x coordinate in the IR's frame -- what
#: `tolerance` compares against a hole's `cx` and `resolve` writes into a cut-out's corner.
_X_COORD_PROPS = frozenset({"x", "cx", "center.x", "corner.x"})


def _shift_x_dimension(dim: dict[str, Any], dx: float) -> dict[str, Any]:
    """A coordinate moves with the part it locates; a length does not.

    MEASURED 2026-09-24 on 143-260302-5738-NGN: the join moved page 2's parts 428 and
    452.5 mm along x, and every `h1.x = 7` stayed 7 -- so verify compared 7 with 443 and
    raised `dimension_mismatch`, and `resolve` would have written a window's `corner.x`
    back onto the FIRST part.
    """
    target = str(dim.get("target") or "")
    _, _, prop = target.partition(".")
    if abs(dx) < 1e-12 or "," in target or prop.lower() not in _X_COORD_PROPS:
        return dim
    try:
        return {**dim, "value": float(dim.get("value")) + dx}
    except (TypeError, ValueError):
        return dim


def _shift_side_cut(cut: dict[str, Any], dx: float) -> dict[str, Any]:
    """A cut through one face of a part moves with the part: along x, which is the cut's
    ``u`` on the web (``xz``) and its start ``offset`` on the flange (``yz``)."""
    if abs(dx) < 1e-12:
        return cut
    out = dict(cut)
    try:
        if str(cut.get("plane")) == "leg":
            # A cut through an inclined leg is placed from the leg's own origin in the section.
            o = list(cut.get("origin") or [])
            out["origin"] = [float(o[0]) + dx, *o[1:]]
        elif str(cut.get("plane")) == "xz":
            c = list(cut.get("center") or [])
            out["center"] = [float(c[0]) + dx, *c[1:]]
        else:
            out["offset"] = float(cut.get("offset") or 0.0) + dx
    except (TypeError, ValueError, IndexError):
        return cut
    return out


def _lone_flat_profile(ir: dict[str, Any]) -> str | None:
    """The profile of this page's only flat part (a rect or circle built by one add extrude), else ``None``."""
    kinds = {
        str(e.get("id")): str(e.get("kind") or "").lower()
        for e in ir.get("entities") or [] if isinstance(e, dict) and e.get("id")
    }
    adds = [
        str(o.get("profile") or "") for o in ir.get("ops") or []
        if isinstance(o, dict) and str(o.get("kind") or "").lower() == "extrude"
        and str(o.get("op") or "add").lower() == "add"
    ]
    if len(adds) != 1 or kinds.get(adds[0]) not in ("rect", "circle"):
        return None
    return adds[0]


def _own_thickness(dim: dict[str, Any], profile: str | None) -> dict[str, Any]:
    """A page's bare ``thickness`` / ``t`` is the thickness of its one part: name that part.

    MEASURED 2026-11-26 on 013-260303-4586-HT (two plates, `6ᵗ` and `4ᵗ`): each child read its own note and wrote
    it as `thickness`. Joined, the two became `p1_thickness` and `p1b_thickness`, which name no part, so the per-part
    rule in `resolve` found nothing and gave BOTH plates the larger, 6 mm. As `p1b_plate.t` it stays that plate's.
    """
    if profile is None or str(dim.get("target") or "").strip().lower() not in ("thickness", "t"):
        return dim
    return {**dim, "target": f"{profile}.t"}


def _place_page_ir(ir: dict[str, Any], *, prefix: str, dx: float) -> dict[str, Any]:
    """Prefix this page's ids and translate it so it sits at ``dx``."""
    placed: dict[str, Any] = {}
    lone = _lone_flat_profile(ir)
    for key in ("entities", "ops", "features", "dimensions"):
        items = ir.get(key) or []
        if not isinstance(items, list):
            placed[key] = []
            continue
        out_items: list[Any] = []
        for item in items:
            if not isinstance(item, dict):
                continue
            if key == "dimensions":
                item = _own_thickness(item, lone)
            moved = _shift_geom(_rewrite_ids(item, prefix), dx)
            if key == "dimensions":
                moved = _shift_x_dimension(moved, dx)
            out_items.append(moved)
        placed[key] = out_items
    placed["side_cuts"] = [
        _shift_side_cut(_rewrite_ids(c, prefix), dx)
        for c in (ir.get("side_cuts") or []) if isinstance(c, dict)
    ]
    clarify = ir.get("clarify") or []
    placed["clarify"] = [c for c in clarify if isinstance(c, dict)]
    return placed


#: Records a CHILD writes about its own reading that the standing notes are derived from.
#: The join builds fresh metadata and used to drop them all, so a guess made inside a
#: part lost its note the moment the part joined its document (audit 2026-09-24, G2).
_SUMMED_CHILD_RECORDS = (
    "slot_length_unread", "feature_cap_overrun", "feature_cap_dropped",
    "features_dropped_by_repair", "hole_size_unread", "bend_repair_dropped_features",
    "hole_diameter_unread",
)
_ANY_CHILD_RECORDS = ("ocr_only_fallback", "gauge_unread", "pcd_inferred", "ocr_bolt_pcd_source",
                       "bend_read_by_model", "bracket_details_from_ink")


def _carry_child_evidence(carried: dict[str, Any], meta: Any) -> None:
    if not isinstance(meta, dict):
        return
    for key in _SUMMED_CHILD_RECORDS:
        try:
            n = int(meta.get(key) or 0)
        except (TypeError, ValueError):
            n = 0
        if n > 0:
            carried[key] = int(carried.get(key) or 0) + n
    for key in _ANY_CHILD_RECORDS:
        if meta.get(key) and key not in carried:
            carried[key] = meta[key]
    # Records that are a COUNT plus a detail, so they add up rather than pick one: the holes a
    # part's layout added with a neighbour's diameter, and the holes read as slots from the ink.
    # Without them the operator notes derived from these records vanished at the join.
    for key, listed in (("hole_diameters_copied", "diameters"), ("slots_from_ink", "slots")):
        rec = meta.get(key)
        if isinstance(rec, dict):
            try:
                n = int(rec.get("count") or 0)
            except (TypeError, ValueError):
                n = 0
            if n > 0:
                into = carried.setdefault(key, {"count": 0, listed: []})
                into["count"] = int(into.get("count") or 0) + n
                merged = [*into.get(listed, []), *(rec.get(listed) or [])]
                into[listed] = sorted(set(merged)) if listed == "diameters" else merged
    # Plates sized by their printed chains (and holed by their drawn marks) add up across parts: the operator is
    # told how many plates and holes were read that way, not only about the first.
    chained = meta.get("plate_from_chains")
    if isinstance(chained, dict) and chained.get("to"):
        into = carried.setdefault("plate_from_chains", {"plates": 0, "holes": 0, "diameters": [], "sizes": []})
        into["plates"] = int(into.get("plates") or 0) + 1
        into["holes"] = int(into.get("holes") or 0) + int(chained.get("holes") or 0)
        if chained.get("diameter") or chained.get("diameters"):
            into["diameters"] = sorted({*into.get("diameters", []),
                                        *(float(d) for d in chained.get("diameters") or [chained["diameter"]])})
        into["sizes"] = [*into.get("sizes", []), list(chained["to"])]
        if chained.get("outline") == "polygon":
            into["cut_corner_plates"] = int(into.get("cut_corner_plates") or 0) + 1
        if chained.get("unplaced"):
            into["unplaced"] = int(into.get("unplaced") or 0) + int(chained["unplaced"])
        if chained.get("slots"):
            into["slots"] = int(into.get("slots") or 0) + int(chained["slots"])
            into.setdefault("slot_size", chained.get("slot_size"))
        if chained.get("rounded_corners_square"):
            into["rounded_corners_square"] = (int(into.get("rounded_corners_square") or 0)
                                              + int(chained["rounded_corners_square"]))
        if chained.get("diameter_from") == "sheet":
            into["diameter_from"] = "sheet"
    # Corners rounded from the ink add up across parts the same way.
    rounded = meta.get("corner_radii_from_ink")
    if isinstance(rounded, dict) and isinstance(rounded.get("corners"), dict) and rounded["corners"]:
        into = carried.setdefault("corner_radii_from_ink", {"count": 0, "radii": []})
        into["count"] = int(into.get("count") or 0) + len(rounded["corners"])
        into["radii"] = sorted({*into.get("radii", []), *rounded["corners"].values()})
    # A body a page set aside is a part the joined model does not contain; without its
    # record the only trace was the dimensions it left behind (2026-09-24, KS-452 p2).
    split = meta.get("multi_body_split")
    if isinstance(split, dict) and split.get("set_aside"):
        into = carried.setdefault("multi_body_split", {"kept": [], "set_aside": []})
        into["kept"] = [*into.get("kept", []), *(split.get("kept") or [])]
        into["set_aside"] = [*into.get("set_aside", []), *(split.get("set_aside") or [])]


def combine_page_irs(
    pages: Sequence[tuple[int, dict[str, Any]]],
) -> dict[str, Any]:
    """Sit each page's solid beside the last. Each page was extracted ALONE.

    Ids are prefixed (``p2_plate``) so two pages that both named their outline
    ``plate`` do not collide. ``keep_all_bodies`` stops the on-sheet splitter
    from throwing away the smaller pages after the join.
    """
    out: dict[str, Any] = {
        "schema_version": 2,
        "units": "mm",
        "entities": [],
        "ops": [],
        "features": [],
        "side_cuts": [],
        "dimensions": [],
        "clarify": [],
        "parts": [],
        "metadata": {"keep_all_bodies": True, "pages_modelled": []},
    }
    cursor = 0.0
    modelled: list[int] = []
    seen_codes: set[str] = set()
    bends_dropped: list[dict[str, Any]] = []
    page_text: list[tuple[int, str]] = []
    page_full: list[tuple[int, str]] = []
    page_seen: dict[int, int] = {}
    first_units: str | None = None
    # A PAGE IS "MODELLED" ONLY ONCE IT HAS A BODY. It was counted before the three
    # skips below -- no entities, a leading cut, only forming ops -- so `pages_modelled`
    # and the part picker listed parts the joined model did not contain, and verify had
    # no way to know one was missing (audit 2026-09-24, G2). Each page that contributes
    # nothing is named, with why, and the standing notes report it.
    without_body: list[dict[str, Any]] = []
    carried: dict[str, Any] = {}
    for page, ir in pages:
        ir = ir if isinstance(ir, dict) else {}
        _carry_child_evidence(carried, ir.get("metadata"))
        ents_in = [e for e in (ir.get("entities") or []) if isinstance(e, dict)]
        minx, maxx = _x_span(ents_in)
        dx = cursor - minx
        # ONE PAGE CAN CARRY TWO PARTS, and then it appears here twice. The prefix is
        # what keeps two pages that both named their outline `plate` apart, so it has to
        # separate two PARTS off one page as well: `p1_`, then `p1b_`. Without it the
        # second plate on 452-260702-100-KS-452 page 1 overwrites the first and the
        # split that found it gains nothing.
        _seen = page_seen.get(int(page), 0)
        page_seen[int(page)] = _seen + 1
        _suffix = "" if _seen == 0 else chr(ord("a") + _seen)
        placed = _place_page_ir(ir, prefix=f"p{int(page)}{_suffix}_", dx=dx)
        ents = placed["entities"]
        if first_units is None and ir.get("units"):
            first_units = str(ir.get("units"))
        for c in placed["clarify"]:
            code = str(c.get("code") or "")
            if code and code not in seen_codes:
                out["clarify"].append(c)
                seen_codes.add(code)
        if not ents:
            without_body.append({"page": int(page), "suffix": _suffix, "reason": "no_entities"})
            continue
        # The first op of the COMBINED document must still be an add. A page that
        # opened with a cut is dropped rather than poisoning the join.
        ops_in = [o for o in (placed.get("ops") or []) if isinstance(o, dict)]
        if not out["ops"] and ops_in and str(ops_in[0].get("op") or "add").lower() == "cut":
            without_body.append({"page": int(page), "suffix": _suffix, "reason": "leading_cut"})
            continue
        # A sheet_bend / loft / tray owns THE whole solid in the emitter. Two of them
        # on one IR is a typed refusal ("a part cannot be both a sheet_bend and a
        # sheet_bend") — measured 2026-09-13 on Metalman FAX 452-260702 after the three
        # pages were joined. Each page already carries the formed polygon as an extrude;
        # that is the solid we keep, and the bend metadata stays on the child's record.
        #
        # AND A PART SHOWN FLAT THAT THE SHEET BENDS HAS TO SAY SO. Dropping the op is
        # forced by the emitter; dropping it in silence is not. MEASURED 2026-09-14 on
        # the same fax: page 2 is `t3.2 Z曲げ` and page 3 `t3.2 L曲げ`, each forms
        # correctly when read on its own, and the joined document showed the operator
        # three flat plates with nothing anywhere saying a bend had been removed. The
        # page's own record keeps what was taken off it.
        _dropped = [
            str(o.get("kind") or "").lower() for o in ops_in
            if str(o.get("kind") or "").lower() in {"sheet_bend", "loft", "sheet_tray"}
        ]
        if _dropped:
            # HOW THE PART IS KEPT, so the operator is told what they are looking at: a part
            # whose body is a formed profile (polygon / path) stays as that folded section
            # extruded along its length; one with a plain rectangle is a flat blank.
            _formed = any(
                isinstance(e, dict) and e.get("kind") in ("polygon", "path") for e in ents_in
            )
            bends_dropped.append({
                "page": int(page), "ops": sorted(set(_dropped)),
                "kept_as": "formed_section" if _formed else "flat_blank",
            })
        ops_in = [
            o for o in ops_in
            if str(o.get("kind") or "").lower() not in {"sheet_bend", "loft", "sheet_tray"}
        ]
        if not ops_in:
            without_body.append({"page": int(page), "suffix": _suffix, "reason": "forming_only"})
            continue
        modelled.append(int(page))
        # THE JOINED DOCUMENT KEEPS WHAT ITS PAGES READ. This builds a fresh metadata
        # dict, so every page's `ocr_text` was dropped and the combined IR reached the
        # rest of the pipeline with ZERO characters of text -- blind to every rule that
        # asks the drawing what it says: the bend, the gauge, the material, the
        # quantity, every callout.
        #
        # MEASURED 2026-09-14 on 452-260702-100-KS-452. Page 2 read alone carries 1286
        # characters including `Z-bend (Z曲げ)`, `bend_evidence` finds it, and the page
        # forms. The same page inside its own document contributed that text to nothing:
        # the joined IR's `ocr_text` was empty, so the sheet's own `t3.2 Z曲げ` could not
        # be seen by anything downstream and three folded parts shipped flat.
        _pm = ir.get("metadata") if isinstance(ir.get("metadata"), dict) else {}
        _pt = str(_pm.get("ocr_text") or "").strip()
        if _pt:
            page_text.append((int(page), _pt))
            page_full.append((int(page), str(_pm.get("ocr_text_full") or _pt).strip()))
        out["entities"].extend(ents)
        out["ops"].extend(ops_in)
        out["features"].extend(placed["features"])
        out["side_cuts"].extend(placed["side_cuts"])
        out["dimensions"].extend(placed["dimensions"])
        width = max(0.0, maxx - minx)
        cursor = cursor + width + PAGE_GAP_MM
    if first_units:
        out["units"] = first_units
    out["metadata"]["pages_modelled"] = sorted(set(modelled))
    if without_body:
        out["metadata"]["parts_without_body"] = without_body
    for key, value in carried.items():
        out["metadata"].setdefault(key, value)
    if len(modelled) != len(set(modelled)):
        out["metadata"]["parts_per_page"] = {
            str(k): v for k, v in sorted(page_seen.items()) if v > 1
        }
    if page_text:
        # Each page's text is LABELLED with the page it came off, so a reader of the
        # joined document can still tell which part a callout belongs to.
        # The LABELS are not negotiable -- a page that read something keeps its mark
        # even when the budget leaves almost no room for its body -- so the room the
        # pages share is what is left after the marks and the separators.
        marks = [PAGE_TEXT_MARK.format(page=p) for p, _ in page_text]
        room = (
            PAGE_TEXT_CAP
            - sum(len(m) for m in marks)
            - len(PAGE_TEXT_JOIN) * (len(page_text) - 1)
        )
        bodies = _fair_share([b for _, b in page_text], max(0, room))
        out["metadata"]["ocr_text"] = PAGE_TEXT_JOIN.join(
            mark + body for mark, body in zip(marks, bodies)
        )
        out["metadata"]["ocr_text_by_page"] = True
        # Every page's WHOLE text as well, labelled the same way: the commit-point verify
        # reads it, where the fair-shared text above would hide a callout past each
        # page's share (audit 2026-09-24, A5).
        full = PAGE_TEXT_JOIN.join(
            mark + body for mark, (_, body) in zip(marks, page_full)
        )
        if len(full) > len(out["metadata"]["ocr_text"]):
            out["metadata"]["ocr_text_full"] = full
    if bends_dropped:
        out["metadata"]["bends_dropped_on_join"] = bends_dropped
    if len(modelled) >= 2:
        # ONE ENTRY PER PART MODELLED, not per page. A page drawing two plates is two
        # parts here exactly as it is two prefixes above; built per page, the picker
        # offered three entries for a four-part model and the second plate could not be
        # selected at all (MEASURED 2026-09-14 on 452-260702-100-KS-452).
        _nth: dict[int, int] = {}
        parts_out: list[dict[str, Any]] = []
        for p in modelled:
            index = _nth.get(int(p), 0)
            _nth[int(p)] = index + 1
            label = f"p{p}" + (f" #{index + 1}" if index else "")
            parts_out.append({
                "id": page_part_id(p, index),
                "label": label,
                "page": p,
                "bbox": None,
                "ocr_excerpt": "",
            })
        out["parts"] = parts_out
    return out
