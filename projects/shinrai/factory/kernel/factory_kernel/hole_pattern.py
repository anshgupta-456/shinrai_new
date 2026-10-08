"""Evidence-grounded hole-pattern extraction and placement."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from factory_kernel.ocr_alphabet import PHI_CLASS_ANCHORED


@dataclass
class HolePattern:
    diameter: float | None = None
    count: int = 0
    rows: int = 1
    cols: int = 0
    pitch_x: float | None = None
    pitch_y: float | None = None
    offset_x: float | None = None
    offset_y: float | None = None
    centered_x: bool = False
    centered_y: bool = False
    pcd: float | None = None            # bolt-circle pitch-circle diameter (P.C.D)
    start_angle: float = 0.0            # first bolt angle, degrees
    coordinates: list[tuple[float, float]] = field(default_factory=list)
    evidence: list[str] = field(default_factory=list)


# の = common JA-OCR misread of handwritten φ (e.g. "2×3-の6", "6-の9").
# `O` and `$` are how OCR spells φ on a bad fax. merge.py's _RE_DIAMETER carries the same
# two, and both readers have to know the same alphabet or a callout is a diameter in one
# place and a bare number in the other. The class is case-sensitive, so a lowercase o is
# never a hole. Measured 2026-09-10 on normaldrawing_1, whose 4-φ13 prints as "$13".
_COUNT_DIA = re.compile(r"(\d+)\s*[-xX×－ー‐–—]\s*" + PHI_CLASS_ANCHORED + r"\s*(\d+(?:\.\d+)?)")
_GRID_DIA = re.compile(r"(\d+)\s*[xX×]\s*(\d+)\s*[-－ー‐–— ]*\s*" + PHI_CLASS_ANCHORED + r"\s*(\d+(?:\.\d+)?)")
# JIS drill notation: "2-6.6キリ" = two 6.6 mm drilled holes, "3-8リーマ" = three reamed.
# The diameter carries NO φ, so every reader above this line is blind to it.
# MEASURED 2026-09-10 on a 9-page customer quotation (DUY-192): 14 キリ callouts and NOT
# ONE φ/Φ/ø on the whole document — a φ-anchored reader sees a drawing with no holes at
# all, which is exactly what shipped (0 modelled against 4 called out).
# The separator is whatever the fax made of a dash (-, ー, 〜, ...) and the decimal point
# comes back as "." or ",". `キリ`/`リーマ` is the anchor and it is required: a bare
# "2-6.6" is far too common a dimension pair to read as a hole.
_COUNT_DRILL = re.compile(r"(\d+)\s*[-－ー‐–—〜～]\s*(\d+(?:[.,．，]\d+)?)\s*(?:キリ|リーマ)")
#: A drilled hole is a drill bit, not an outline. 66 mm is not a drill; 6.6 is. This is
#: what makes the lost-separator form `3〜66キリ` — measured on the same sheet — REFUSE
#: rather than cut a 66 mm hole. More corrupt forms (`3〜6月6キリ`, `366キリ`) match
#: nothing at all. An invented hole is a feature nobody drew, at coordinates nobody read,
#: in a part someone may cut.
DRILL_MIN_MM = 0.5
DRILL_MAX_MM = 50.0
DRILL_MAX_COUNT = 64

#: `穴は 13φ` / `穴はφ13` / `穴：13φ` / `5φ穴` — the holes ARE that size. There is no `n-`
#: prefix (a mail-sheet never writes `1-φ13`). The word 穴は is the statement that
#: these digits are bores, not a shaft. A bare φ on its own stays a diameter, not a
#: hole count; that is still `n-φd`.
#:
#: `％`/`%` join only HERE. Measured 2026-09-13 on Metalman page 1: direct OCR of
#: ``穴は 13φ`` wrote ``穴は13％``. A percent is not a diameter on a title block
#: (`割引 13％`); after 穴は it can only be the ring of the φ.
_STATED_PHI = f"(?:{PHI_CLASS_ANCHORED}|[％%])"
_STATED_HOLE = re.compile(
    r"(?:穴は|穴\s*[:：])\s*(?:"
    + _STATED_PHI
    + r"\s*(\d+(?:\.\d+)?)|(\d+(?:\.\d+)?)\s*"
    + _STATED_PHI
    + r")"
    r"|(?<!\d)(\d+(?:\.\d+)?)\s*"
    + _STATED_PHI
    + r"\s*穴"
)

#: The SAME statement as the doc lane writes it in English: `**Hole:** 13 φ`, `Hole: φ13`.
#: The doc lane TRANSLATES a Japanese sheet into a labelled summary -- `_SLOT_W_LABEL`
#: below already reads slots that way ("the doc lane writes `**Slot Width:** 10 mm`") --
#: and this reader knew only the drawing's own spelling.
#:
#: MEASURED 2026-09-14 on 452-260702-100-KS-452. PaddleOCR's read of page 1 is unusable
#: (`t2.3 L曲げ（黒皮でok）5φ穴` prints as `ｔ２、３ 一面け（窯皮てøk / 5o3 Ｓゃ穴`), so this
#: line was the only surviving statement of the bore on the sheet. Eighteen holes
#: shipped at Ø7 against a document that says 13 in plain words.
#:
#: The φ ring is REQUIRED and the `％` tolerance is NOT extended here: `％` is measured
#: damage to a HANDWRITTEN ring after 穴は, and a label the doc lane typed carries none
#: -- while `Hole: 13%` would otherwise read as a 13 mm bore.
_STATED_HOLE_EN = re.compile(
    r"\bholes?\s*\**\s*[:：]\s*\**\s*(?:"
    + PHI_CLASS_ANCHORED
    + r"\s*(\d+(?:\.\d+)?)|(\d+(?:\.\d+)?)\s*"
    + PHI_CLASS_ANCHORED
    + r")",
    re.IGNORECASE,
)

# A SLOT is not a circle, so no circle detector can ever find one and no `n-φd` reader
# can ever read one. MEASURED 2026-09-11 on 162-260701-940-BIN-162-CAD-162: the sheet
# draws two obround slots and calls them `長穴 (10×20)`; `detect_circles` returned
# raw_count=0 — it found no CANDIDATES, not candidates it then filtered — and the doc
# lane wrote "two elongated slots (long holes) arranged vertically along the centerline"
# in plain words. Nothing in the product read either, so the job shipped `features: 0`
# and said nothing about them.
#
# `長穴`/`長孔` (JA), `slot`/`obround` (EN). The size is the pair beside it; the count is
# an optional `n-` prefix, exactly as `n-φd` writes it.
SLOT_WORD = r"(?:長穴|長孔|ながあな|slot|obround)"
_SLOT_CALLOUT = re.compile(
    r"(?:(\d+)\s*[-－ー‐–—〜～]\s*)?" + SLOT_WORD +
    # The gap is wide enough for a LABEL. A drawing writes `長穴 10x20`, but the doc lane
    # writes `**Slot Dimensions:** 10 x 20 mm` — measured 2026-09-11 — and a 6-character
    # window missed it by eight. Newlines are allowed because a DRAWING puts the word on
    # one line and `(10x20)` on the next — which is how 162-260701 prints it. The slot
    # word is still required and the bounds below still have to pass, so a 24-character
    # window admits a label, not a distant coincidence.
    r"\D{0,24}" + '(\\d+(?:[.,．，]\\d+)?)(?:\\s*mm)?\\s*(?:\\([^)]{0,14}\\))?\\s*[xX×＊*]\\s*(\\d+(?:[.,．，]\\d+)?)',
    re.IGNORECASE,
)
#: The same fact written as two labelled lines, which is the other form the doc lane uses:
#: `**Slot Width:** 10 mm` / `**Slot Length:** 20 mm`.
_SLOT_W_LABEL = re.compile(
    r"slot\s*width\W{0,4}(\d+(?:[.,．，]\d+)?)|長穴\s*幅\W{0,4}(\d+(?:[.,．，]\d+)?)",
    re.IGNORECASE,
)
_SLOT_L_LABEL = re.compile(
    r"slot\s*(?:length|height)\W{0,4}(\d+(?:[.,．，]\d+)?)|長穴\s*(?:長さ|高さ)\W{0,4}(\d+(?:[.,．，]\d+)?)",
    re.IGNORECASE,
)
#: A slot is a cut feature, not an outline. Same reasoning as the drill bounds: the guard
#: is what makes a mis-read refuse instead of cutting a metre-long hole.
SLOT_MIN_MM = 0.5
SLOT_MAX_MM = 500.0


@dataclass
class SlotCallout:
    """``n-長穴 W×L`` as read. WIDTH is the short side, LENGTH the long one."""

    count: int
    width: float
    length: float
    evidence: str = ""


def parse_slot_callouts(text: str) -> list[SlotCallout]:
    """Every slot callout the text states. Empty list when it states none.

    Reads TEXT only and owns no coordinates — where the slots sit stays the job of the
    lanes that look at the page. This says how many there are and how big, which is
    exactly what a drawing writes down and what nothing here was reading.
    """
    out: list[SlotCallout] = []
    for m in _SLOT_CALLOUT.finditer(text or ""):
        raw_count, a, b = m.group(1), m.group(2), m.group(3)
        try:
            count = int(raw_count) if raw_count else 1
            first = float(a.replace(",", ".").replace("，", ".").replace("．", "."))
            second = float(b.replace(",", ".").replace("，", ".").replace("．", "."))
        except (TypeError, ValueError):
            continue
        if not 1 <= count <= DRILL_MAX_COUNT:
            continue
        width, length = min(first, second), max(first, second)
        if not (SLOT_MIN_MM <= width <= SLOT_MAX_MM and SLOT_MIN_MM <= length <= SLOT_MAX_MM):
            continue
        out.append(SlotCallout(count=count, width=width, length=length,
                               evidence=m.group(0)))
    if out:
        return out
    # No inline pair — try the labelled form. A label says WHICH dimension it is, which
    # is stronger evidence than a bare pair, not weaker.
    def _labelled(pattern: "re.Pattern[str]") -> float | None:
        m = pattern.search(text or "")
        if not m:
            return None
        raw = next((g for g in m.groups() if g), None)
        try:
            return float(raw.replace(",", ".").replace("，", ".").replace("．", "."))
        except (TypeError, ValueError, AttributeError):
            return None

    lw, ll = _labelled(_SLOT_W_LABEL), _labelled(_SLOT_L_LABEL)
    if lw is not None and ll is not None and lw != ll:
        width, length = min(lw, ll), max(lw, ll)
        if SLOT_MIN_MM <= width <= SLOT_MAX_MM and SLOT_MIN_MM <= length <= SLOT_MAX_MM:
            out.append(SlotCallout(count=1, width=width, length=length,
                                   evidence="slot width/length labels"))
        return out
    # ONE size, or two the same. A slot whose two labels agree is not square -- a
    # drawing dimensions an obround by its WIDTH and by the distance between its arc
    # centres, and a doc lane that reads both as "12" has read the width twice. Either
    # way the sheet has stated a slot and how wide it is, and nothing about how long:
    # that is the `n-φd長穴` case, a slot by its width alone, whose length the ink has
    # to supply. MEASURED 2026-09-12 on 590-260625-9253-MH: `Slot Width: 12.0` and
    # `Slot Height: 12.0` for a 24 x 12 obround, read as no slot at all.
    only = lw if lw is not None else ll
    if only is not None and SLOT_MIN_MM <= only <= SLOT_MAX_MM:
        out.append(SlotCallout(count=1, width=only, length=only,
                               evidence="slot width label only; length unread"))
    return out


#: A slot called out by its WIDTH alone -- `3-Φ12長穴`, `2-φ8 長穴` -- the way a drawing
#: writes a slot whose length is dimensioned on the view instead of in the callout. The
#: count and the width are read here; the length is not, and a caller that models these
#: as round holes has to say so.
_SLOT_BY_WIDTH = re.compile(
    r"(\d+)\s*[-－ー‐–—〜～]\s*" + PHI_CLASS_ANCHORED + r"\s*(\d+(?:[.,．，]\d+)?)"
    r"\s*(?:\([^)]{0,20}\))?\s*" + SLOT_WORD,
    re.IGNORECASE,
)


def slot_callouts_by_width(text: str) -> list[tuple[int, float]]:
    """``(count, width)`` for every `n-φd長穴` -- a slot called out by its WIDTH alone.

    The sized spelling `n-長穴 W×L` is `parse_slot_callouts`; this is the other one, where
    the drawing gives the width and leaves the length to the view. De-duplicated on
    (count, width), because the doc lane writes the callout and then glosses it.
    """
    out: list[tuple[int, float]] = []
    seen: set[tuple[int, float]] = set()
    for m in _SLOT_BY_WIDTH.finditer(text or ""):
        try:
            count = int(m.group(1))
            width = float(m.group(2).replace(",", ".").replace("，", ".").replace("．", "."))
        except (TypeError, ValueError):
            continue
        if not (1 <= count <= DRILL_MAX_COUNT) or not (SLOT_MIN_MM <= width <= SLOT_MAX_MM):
            continue
        key = (count, width)
        if key in seen:
            continue
        seen.add(key)
        out.append(key)
    return out


def stated_slot_count(text: str) -> int:
    """How many slots the sheet states, in either spelling.

    `n-長穴 W×L` (sized) and `n-φd長穴` (width only) are both statements that slots exist.
    A lane that models neither has missed something the drawing said; a lane that models
    them as round holes has read the count and the width and not the length. This is the
    number that tells those two cases apart, which `complex_drawing` could not: it fired
    the same hard block for both (MEASURED 2026-09-11, 074-NAM -- six holes modelled
    against six called out, and still "slots but none were modeled").
    """
    blob = text or ""
    total = sum(s.count for s in parse_slot_callouts(blob))
    seen: set[tuple[int, str]] = set()
    for m in _SLOT_BY_WIDTH.finditer(blob):
        try:
            count = int(m.group(1))
        except (TypeError, ValueError):
            continue
        key = (count, m.group(2).replace(",", ".").replace("，", ".").replace("．", "."))
        if key in seen or not 1 <= count <= DRILL_MAX_COUNT:
            continue
        seen.add(key)
        total += count
    return total


_PITCH_X = re.compile(r"(?:X\s*(?:pitch|ピッチ)|pitch\s*X)\s*[:＝=]?\s*(\d+(?:\.\d+)?)", re.I)
_PITCH_Y = re.compile(r"(?:Y\s*(?:pitch|ピッチ)|pitch\s*Y)\s*[:＝=]?\s*(\d+(?:\.\d+)?)", re.I)
_PITCH_PAIR = re.compile(r"(?:pitch|ピッチ|P)\s*[:＝=]?\s*(\d+(?:\.\d+)?)\s*[xX×]\s*(\d+(?:\.\d+)?)", re.I)
_PITCH_SINGLE = re.compile(r"(?:pitch|ピッチ|P)\s*[:＝=]?\s*(\d+(?:\.\d+)?)", re.I)
_OFFSET_X = re.compile(r"(?:X\s*(?:offset|オフセット|端面距離)|(?:offset|オフセット)\s*X)\s*[:＝=]?\s*(\d+(?:\.\d+)?)", re.I)
_OFFSET_Y = re.compile(r"(?:Y\s*(?:offset|オフセット|端面距離)|(?:offset|オフセット)\s*Y)\s*[:＝=]?\s*(\d+(?:\.\d+)?)", re.I)
_COORD = re.compile(
    r"(?:hole\s*)?X\s*[:＝=]?\s*(\d+(?:\.\d+)?)\s*[,/ ]+\s*Y\s*[:＝=]?\s*(\d+(?:\.\d+)?)",
    re.I,
)
_CENTER_X = re.compile(r"(?:X\s*(?:centered|symmetric)|左右対称|幅中心|centerline\s*X)", re.I)
_CENTER_Y = re.compile(r"(?:Y\s*(?:centered|symmetric)|上下対称|高さ中心|centerline\s*Y|中心線上)", re.I)
# Bolt-circle / pitch-circle diameter: "P.C.D 80", "PCDø80", "ピッチ円 80", "ボルト円 Ø80".
_PCD = re.compile(r"(?:P\.?\s*C\.?\s*D\.?|ピッチ円|ボルト円)\s*[:＝=]?\s*[øØΦφ]?\s*(\d+(?:\.\d+)?)", re.I)
# Equal angular spacing on a bolt circle (e.g. 60° → 6 holes).
_EQUAL_ANGLE = re.compile(r"(?<![\d.])(15|20|30|45|60|72|90|120)\s*[°度]")


def _read_drill_callout(blob: str) -> tuple[int, float, str] | None:
    """``(count, diameter_mm, evidence)`` from an ``n-dキリ`` callout, or ``None``.

    Every rejection here is deliberate. The count and the diameter both have to survive
    a plausibility check, because this lane's whole job is to put holes into a solid
    somebody may cut, on the strength of a line of fax OCR.
    """
    for match in _COUNT_DRILL.finditer(blob or ""):
        try:
            count = int(match.group(1))
            diameter = float(
                match.group(2).replace(",", ".").replace("，", ".").replace("．", ".")
            )
        except (TypeError, ValueError):
            continue
        if not 1 <= count <= DRILL_MAX_COUNT:
            continue
        if not DRILL_MIN_MM <= diameter <= DRILL_MAX_MM:
            continue
        return count, diameter, match.group(0)
    return None


def _read_stated_hole(blob: str) -> tuple[float, str] | None:
    """``(diameter_mm, evidence)`` from ``穴は 13φ`` / ``5φ穴``, or ``None``.

    There is no count. The note says how big the holes ARE; ink, the named ids,
    and the operator own how many. Returning 1 here made ``expected_hole_count``
    and the feature cap treat a size as a ceiling of one — measured 2026-09-13
    on Metalman FAX 452-260702, nine named Ø13 holes capped to h1.
    """
    match = _STATED_HOLE.search(blob or "")
    if match is None:
        # The drawing's own spelling first; the doc lane's translation only when the
        # sheet itself said nothing this reader could make out.
        match = _STATED_HOLE_EN.search(blob or "")
    if match is None:
        return None
    raw = next((g for g in match.groups() if g is not None), None)
    try:
        diameter = float(raw)
    except (TypeError, ValueError):
        return None
    if not DRILL_MIN_MM <= diameter <= DRILL_MAX_MM:
        return None
    return diameter, match.group(0)


#: A pattern stated in PROSE rather than as a callout: `12 holes arranged in a
#: rectangular perimeter pattern`, `Hole Pattern (6 holes)`, `12個の穴`. The doc lane
#: DESCRIBES a drawing it could not resolve into features, and that description is
#: still the sheet saying how many holes it has.
#:
#: The digits must touch the word. `80 mm between adjacent holes` states a PITCH, and a
#: looser window reads the pitch as a quantity.
#: The ring itself, in every spelling this file already accepts for one.
_RING = re.compile(r"[ØøΦφ]")
_WORDED_COUNT = re.compile(
    r"(?<!\d)(\d{1,3})\s*(?:holes|穴)|穴\s*(\d{1,3})\s*個|(\d{1,3})\s*個の穴",
    re.IGNORECASE,
)


def stated_hole_count_in_words(text: str) -> tuple[int, str] | None:
    """``(count, evidence)`` for a hole pattern the sheet states in words, or ``None``.

    THIS DOES NOT BUILD ANYTHING, and must not be wired into
    `verify._expected_feature_count`. That counter feeds
    `constraint_graph._repair_hole_count`, which lays holes out in a ROW until it
    reaches the number it is given -- measured 2026-09-12 on an 80 x 80 flange, twelve
    holes invented at positions nobody read. A count with no positions is a thing to
    TELL the operator, not a thing to cut.

    MEASURED 2026-09-14 on 452-260702-100-KS-452, whose page 1 is described as `12 holes
    arranged in a rectangular perimeter pattern` and modelled two, silently.

    The largest stated number wins: a pattern gives its total and then breaks it down by
    row (`12 ... top row: 3 ... bottom row: 3`), so the rows are parts of the total.
    """
    blob = text or ""
    best: tuple[int, str] | None = None
    for match in _WORDED_COUNT.finditer(blob):
        # A NUMBER BEHIND A RING IS A SIZE. `φ5穴` is one 5 mm hole, which every other
        # reader in this file already knows -- `_STATED_HOLE` has read that exact form
        # as a diameter from the start. MEASURED 2026-09-14: read as "5 holes", it put
        # a warning on 596-260702-3147-BIN, a drawing that was right, and took it from
        # 1.0 to 0.9. A fax puts space after the ring as readily as not (`φ 5穴`), so
        # look back a little rather than exactly one character -- and a lookbehind,
        # being fixed-width, cannot.
        if _RING.search(blob[max(0, match.start() - 3): match.start()]):
            continue
        raw = next((g for g in match.groups() if g is not None), None)
        try:
            count = int(raw)
        except (TypeError, ValueError):
            continue
        # Two is the smallest thing that is a PATTERN; the upper bound is the one every
        # other hole reader here carries.
        if not 2 <= count <= DRILL_MAX_COUNT:
            continue
        if best is None or count > best[0]:
            best = (count, match.group(0).strip())
    return best


#: A metric thread or countersink callout: `2-M5`, `4-M8 タップ`, `2-M5用皿モミ`. This is
#: ordinary JIS/ISO notation, not one sheet's habit -- `n-M<d>` states n holes taking an
#: M<d> screw. RK01-00-002 calls out `2-Ø6` AND `2-M5用皿モミ`, four holes in total, and a
#: reader that could only hold ONE callout shipped two of them and reported the rest as
#: missing (MEASURED 2026-09-11).
_COUNT_THREAD = re.compile(
    r"(\d+)\s*[-－ー‐–—〜～]\s*M\s*(\d+(?:[.,．，]\d+)?)"
)
THREAD_MIN_MM = 1.0
THREAD_MAX_MM = 64.0


@dataclass
class HoleCallout:
    """One counted hole callout: how many, how big, and the text that said so."""

    count: int
    diameter: float
    evidence: str
    kind: str = "hole"          # "hole" | "drill" | "thread"


def _callout_key(raw: str) -> str:
    """Identity of a callout, ignoring how it was typed.

    The doc lane writes a callout and then glosses it -- `2-Ø6 (2 x Ø6)` -- so the same
    statement arrives twice in two spellings. Only the count and the size mean anything.
    """
    token = re.sub(r"\s+", "", raw or "").upper()
    token = re.sub(r"[-X×－ー‐–—〜～]", "|", token)
    token = re.sub(r"[ØøΦφ]", "D", token)
    return re.sub(r"[,．，]", ".", token)


#: `2×` / `2x` immediately before a counted callout: a grid of that many rows.
_GRID_PREFIX = re.compile(r"(?<![\d.])([1-9]\d?)\s*[xX×]\s*$")


def parse_counted_hole_callouts(text: str) -> list[HoleCallout]:
    """EVERY counted hole callout on the sheet, in the order it appears, de-duplicated.

    `parse_hole_pattern` answers with a single pattern, which is the right shape for a
    grid or a bolt circle but cannot hold a drawing that calls out two different holes.
    This reads them all; the caller decides what to do with more than one.
    """
    blob = text or ""
    out: list[HoleCallout] = []
    seen: set[str] = set()

    def add(count: int, diameter: float, raw: str, kind: str,
            lo: float, hi: float, start: int | None = None) -> None:
        # `2×3-φ6` IS SIX HOLES. The patterns below match the `3-φ6` tail, so a grid
        # callout counted one row. MEASURED 2026-09-25 on 5113-260702-372-NAM: `2×3-の6`
        # read as 3 against a doc lane saying "Quantity: 6 holes".
        if start is not None:
            grid = _GRID_PREFIX.search(blob[max(0, start - 8):start])
            if grid:
                count *= int(grid.group(1))
                raw = grid.group(0) + raw
        if not (2 <= count <= DRILL_MAX_COUNT):
            return
        if not (lo <= diameter <= hi):
            return
        key = _callout_key(raw)
        if key in seen:
            return
        seen.add(key)
        out.append(HoleCallout(count=count, diameter=diameter, evidence=raw, kind=kind))

    for m in _COUNT_DIA.finditer(blob):
        add(int(m.group(1)), float(m.group(2)), m.group(0), "hole",
            DRILL_MIN_MM, DRILL_MAX_MM, m.start())
    for m in _COUNT_DRILL.finditer(blob):
        raw_d = m.group(2).replace(",", ".").replace("．", ".").replace("，", ".")
        try:
            add(int(m.group(1)), float(raw_d), m.group(0), "drill",
                DRILL_MIN_MM, DRILL_MAX_MM, m.start())
        except ValueError:
            continue
    for m in _COUNT_THREAD.finditer(blob):
        raw_d = m.group(2).replace(",", ".").replace("．", ".").replace("，", ".")
        try:
            # The modelled hole is the thread's NOMINAL size. A tapped M5 is drilled 4.2
            # and a clearance M5 is 5.5; without reading which, the nominal is the number
            # the drawing actually states, and `diameter_source` records that it came
            # from a thread callout rather than from a measured ø.
            add(int(m.group(1)), float(raw_d), m.group(0), "thread",
                THREAD_MIN_MM, THREAD_MAX_MM, m.start())
        except ValueError:
            continue
    return out


def parse_hole_pattern(text: str) -> HolePattern:
    blob = text or ""
    out = HolePattern()
    grid = _GRID_DIA.search(blob)
    if grid:
        out.rows, out.cols = int(grid.group(1)), int(grid.group(2))
        out.count = out.rows * out.cols
        out.diameter = float(grid.group(3))
        out.evidence.append(grid.group(0))
    else:
        callout = _COUNT_DIA.search(blob)
        if callout:
            out.count = int(callout.group(1))
            out.cols = out.count
            out.diameter = float(callout.group(2))
            out.evidence.append(callout.group(0))
        else:
            # φ said nothing; the sheet may still state the holes as drilled sizes.
            drill = _read_drill_callout(blob)
            if drill:
                out.count, out.diameter, evidence = drill
                out.cols = out.count
                out.evidence.append(evidence)
            else:
                stated = _read_stated_hole(blob)
                if stated:
                    out.diameter, evidence = stated
                    out.evidence.append(evidence)
                    # count stays 0: a size without n- is not a count. Callers that
                    # must place *something* on an otherwise empty plate (the
                    # degraded callout lane) default the count themselves.

    if out.count <= 0:
        ang = _EQUAL_ANGLE.search(blob)
        if ang:
            deg = float(ang.group(1))
            if deg > 0 and abs(360.0 % deg) < 1e-6:
                n = int(round(360.0 / deg))
                if 2 <= n <= 36:
                    out.count = n
                    out.cols = n
                    out.evidence.append(ang.group(0))

    pair = _PITCH_PAIR.search(blob)
    if pair:
        out.pitch_x, out.pitch_y = float(pair.group(1)), float(pair.group(2))
        out.evidence.append(pair.group(0))
    else:
        px, py = _PITCH_X.search(blob), _PITCH_Y.search(blob)
        if px:
            out.pitch_x = float(px.group(1))
            out.evidence.append(px.group(0))
        if py:
            out.pitch_y = float(py.group(1))
            out.evidence.append(py.group(0))
        if not px and not py:
            single = _PITCH_SINGLE.search(blob)
            if single:
                out.pitch_x = float(single.group(1))
                out.evidence.append(single.group(0))

    ox, oy = _OFFSET_X.search(blob), _OFFSET_Y.search(blob)
    if ox:
        out.offset_x = float(ox.group(1))
        out.evidence.append(ox.group(0))
    if oy:
        out.offset_y = float(oy.group(1))
        out.evidence.append(oy.group(0))
    out.centered_x = bool(_CENTER_X.search(blob))
    out.centered_y = bool(_CENTER_Y.search(blob))
    pcd = _PCD.search(blob)
    if pcd:
        out.pcd = float(pcd.group(1))
        out.evidence.append(pcd.group(0))
    out.coordinates = [(float(m.group(1)), float(m.group(2))) for m in _COORD.finditer(blob)]
    if out.coordinates:
        out.count = len(out.coordinates)
        out.evidence.extend(m.group(0) for m in _COORD.finditer(blob))
    return out


def solve_hole_centers(
    pattern: HolePattern,
    *,
    width: float,
    height: float,
) -> tuple[list[tuple[float, float]], list[str]]:
    """Solve only when every axis is evidence-constrained."""
    if pattern.coordinates:
        valid = [(x, y) for x, y in pattern.coordinates if 0 <= x <= width and 0 <= y <= height]
        return valid, ([] if len(valid) == len(pattern.coordinates) else ["hole_coordinate_outside"])
    # Bolt circle (P.C.D): evenly spaced holes on the pitch circle, centred on the plate.
    if pattern.pcd and pattern.count >= 2 and pattern.diameter is not None:
        r = pattern.pcd / 2
        cx, cy = width / 2, height / 2
        start = math.radians(pattern.start_angle or 0.0)
        centers = [
            (cx + r * math.cos(start + 2 * math.pi * i / pattern.count),
             cy + r * math.sin(start + 2 * math.pi * i / pattern.count))
            for i in range(pattern.count)
        ]
        hr = pattern.diameter / 2
        if any(x - hr < 0 or x + hr > width or y - hr < 0 or y + hr > height for x, y in centers):
            return [], ["bolt_circle_outside"]
        return centers, []
    if pattern.count <= 0 or pattern.diameter is None:
        return [], []

    rows = max(1, pattern.rows)
    cols = pattern.cols or pattern.count
    if rows * cols != pattern.count:
        return [], ["hole_grid_count_mismatch"]
    if cols > 1 and pattern.pitch_x is None:
        return [], ["hole_pitch_x_missing"]
    if rows > 1 and pattern.pitch_y is None:
        return [], ["hole_pitch_y_missing"]

    span_x = (cols - 1) * (pattern.pitch_x or 0)
    span_y = (rows - 1) * (pattern.pitch_y or 0)
    if pattern.offset_x is not None:
        start_x = pattern.offset_x
    elif pattern.centered_x:
        start_x = (width - span_x) / 2
    else:
        return [], ["hole_offset_x_missing"]
    if pattern.offset_y is not None:
        start_y = pattern.offset_y
    elif pattern.centered_y:
        start_y = (height - span_y) / 2
    else:
        return [], ["hole_offset_y_missing"]

    centers = [
        (start_x + col * (pattern.pitch_x or 0), start_y + row * (pattern.pitch_y or 0))
        for row in range(rows)
        for col in range(cols)
    ]
    radius = pattern.diameter / 2
    if any(x - radius < 0 or x + radius > width or y - radius < 0 or y + radius > height for x, y in centers):
        return [], ["hole_pattern_outside"]
    return centers, []



# ── §4.2 patterns as patterns: a model-emitted bolt_circle / hole_array → holes ──────
#
# The prompt asks the model to state a repeated hole set as ONE feature with what the
# sheet prints (count + P.C.D, or rows/cols + pitch), instead of enumerating N holes —
# which is where the 152-hole runaway came from. Something has to turn that feature back
# into holes, deterministically, from the numbers the model read and nothing else. This
# does, with the same refusals ``solve_hole_centers`` already makes: a grid without a
# pitch, a circle that does not fit the outline, are notes, not inventions.
#
# It expands only when the model did NOT also enumerate the holes (fewer holes than the
# pattern's count): a model that emitted both the pattern and its holes has already
# said where they are, and adding a second set on top would be the duplicate the label
# on the pattern forbids.

PATTERN_FEATURE_TYPES = frozenset({"bolt_circle", "hole_array", "pattern"})


def _num(v: object) -> float | None:
    try:
        f = float(v)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _profile_frame(ir: dict) -> tuple[str, float, float, float, float] | None:
    """``(kind, x0, y0, w, h)`` of the BASE profile (the first add-op's entity, else the
    first entity): the frame a pattern is placed in. A path/polygon uses its bbox."""
    entities = [e for e in (ir.get("entities") or []) if isinstance(e, dict)]
    if not entities:
        return None
    ops = [o for o in (ir.get("ops") or []) if isinstance(o, dict)]
    base_id = next((str(o.get("profile")) for o in ops if str(o.get("op") or "add") == "add"), None)
    base = next((e for e in entities if str(e.get("id")) == base_id), entities[0])
    kind = str(base.get("kind") or "")
    if kind == "rect":
        w, h = _num(base.get("width")), _num(base.get("height"))
        c = base.get("corner") or [0.0, 0.0]
        if w and h and w > 0 and h > 0:
            return "rect", float(c[0]), float(c[1]), w, h
        return None
    if kind == "circle":
        d = _num(base.get("diameter"))
        c = base.get("center") or [0.0, 0.0]
        if d and d > 0:
            return "circle", float(c[0]) - d / 2, float(c[1]) - d / 2, d, d
        return None
    pts: list[tuple[float, float]] = []
    if kind == "path":
        s = base.get("start") or [0.0, 0.0]
        pts.append((float(s[0]), float(s[1])))
        for seg in base.get("segments") or []:
            to = seg.get("to") if isinstance(seg, dict) else None
            if isinstance(to, (list, tuple)) and len(to) >= 2:
                pts.append((float(to[0]), float(to[1])))
    elif kind == "polygon":
        for p in base.get("points") or []:
            if isinstance(p, (list, tuple)) and len(p) >= 2:
                pts.append((float(p[0]), float(p[1])))
    if len(pts) < 3:
        return None
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return kind, min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)


#: How close a pattern's span must be to a printed number to count as that number.
SPAN_MATCH_TOL = 0.01


def _span_matches_a_dimension(centers: list[tuple[float, float]], ir: dict) -> float | None:
    """The printed dimension a candidate ring's own span reproduces, or ``None``.

    A drawing dimensions where the holes ARE -- the distance across the pattern -- far
    more often than the angle it was rotated to. So a ring whose x- or y-span equals a
    number on the sheet is corroborated BY the sheet; one whose span matches nothing is
    a rotation we chose, and this returns None so the caller refuses it.
    """
    if len(centers) < 2:
        return None
    xs = [c[0] for c in centers]
    ys = [c[1] for c in centers]
    spans = [max(xs) - min(xs), max(ys) - min(ys)]
    for d in (ir.get("dimensions") or []):
        if not isinstance(d, dict):
            continue
        val = _num(d.get("value"))
        if not val or val <= 0:
            continue
        for sp in spans:
            if sp > 0 and abs(sp - val) / val <= SPAN_MATCH_TOL:
                return val
    return None


def _expanded_position_source(
    printed: HolePattern | None, *, count: int, pcd: float | None,
    pitch: float | None, centred: bool,
) -> str:
    """Where an expanded pattern's centres came from: the SHEET, or the vision model.

    Every number a pattern expands from -- count, P.C.D., pitch, offset -- is the
    feature's own `params`, i.e. the model's answer. They were stamped `read` (the schema
    default) whether or not the drawing printed any of them (audit 2026-09-24, B2). They
    are `read` only when the printed callouts independently give the same count and the
    same P.C.D. or pitch; a centred row keeps the name the OCR lane gives it.
    """
    def _close(a: float | None, b: float | None) -> bool:
        return bool(a and b and abs(a - b) <= 0.02 * max(a, b))

    if printed is None or printed.count != count:
        return "vlm_proposed"
    if pcd:
        return "read" if _close(printed.pcd, pcd) else "vlm_proposed"
    if pitch and _close(printed.pitch_x, pitch):
        return "pitch_centred" if centred else "read"
    return "vlm_proposed"


def _angles_contradict_even_spacing(text: str, count: int) -> list[float]:
    """The stated angles that an evenly spaced ring of ``count`` cannot have.

    MEASURED 2026-09-25 on 233-260402-9654-NGN (full-corpus sweep): `9-φ4.5 PCD56` on a
    Ø61 / Ø50 ring, the holes drawn 23° / 45° / 23° / 23° apart -- the doc lane even wrote
    "360° / 9 = 40°, but drawing shows 45° spacing with 23° offset". The ring was laid out
    at 40°, labelled `read` because the count and the P.C.D. were printed, and shipped
    `quote_ready`. One odd angle is a start offset (45° on a 4-hole ring); two different
    ones are a ring that is not even. An unrelated angle elsewhere on the sheet can only
    send a job to review, never change where a hole is cut.
    """
    if count < 2:
        return []
    step = 360.0 / count
    stated = {round(float(a), 1) for a in re.findall(r"(\d+(?:\.\d+)?)\s*[°˚º]", text or "")}
    odd = sorted(a for a in stated if 0.0 < a < 360.0 and min(a % step, step - a % step) > 1.0)
    return odd if len(odd) >= 2 else []


def expand_pattern_features(ir: dict, *, ocr_text: str | None = None) -> tuple[dict, list[str]]:
    """Return ``(ir, notes)``; the SAME ``ir`` object when nothing expanded.

    ``ocr_text`` is the printed evidence the expansion is checked against; when omitted,
    the IR's own ``metadata.ocr_text`` is used. Without printed evidence the holes are
    labelled ``vlm_proposed``, never ``read``.
    """
    if ocr_text is None:
        meta = ir.get("metadata") if isinstance(ir.get("metadata"), dict) else {}
        ocr_text = str(meta.get("ocr_text") or "")
    printed = parse_hole_pattern(ocr_text) if ocr_text else None
    feats = [f for f in (ir.get("features") or []) if isinstance(f, dict)]
    patterns = [
        f for f in feats
        if str(f.get("kind")) == "feature"
        and str(f.get("feature_type") or "").lower() in PATTERN_FEATURE_TYPES
    ]
    if not patterns:
        return ir, []
    holes = [f for f in feats if str(f.get("kind")) == "hole"]
    frame = _profile_frame(ir)
    notes: list[str] = []
    added: list[dict] = []
    for p in patterns:
        pid = str(p.get("id") or "pattern")
        params = p.get("params") if isinstance(p.get("params"), dict) else {}
        count = int(_num(params.get("count") or params.get("pattern_count")) or 0)
        dia = _num(params.get("hole_dia") or params.get("diameter") or params.get("hole_diameter"))
        rows = int(_num(params.get("rows")) or 1)
        cols = int(_num(params.get("cols")) or 0)
        if count <= 0 and rows * cols > 0:
            count = rows * cols
        if count < 2 or not dia or dia <= 0:
            notes.append(f"{pid}:missing_count_or_diameter")
            continue
        if len(holes) + len(added) >= count:
            notes.append(f"{pid}:already_enumerated")
            continue
        if frame is None:
            notes.append(f"{pid}:no_profile_frame")
            continue
        kind, x0, y0, w, h = frame
        pcd = _num(params.get("pcd") or params.get("pattern_pcd") or params.get("bolt_circle_diameter"))
        centers: list[tuple[float, float]]
        if pcd and pcd > 0:
            c = p.get("center") if isinstance(p.get("center"), (list, tuple)) and len(p.get("center")) >= 2 else None
            cx, cy = (float(c[0]), float(c[1])) if c else (x0 + w / 2, y0 + h / 2)
            stated = _num(params.get("start_angle")) or 0.0
            r = pcd / 2
            hr = dia / 2

            def _ring(angle_deg: float) -> list[tuple[float, float]]:
                a = math.radians(angle_deg)
                return [
                    (cx + r * math.cos(a + 2 * math.pi * i / count),
                     cy + r * math.sin(a + 2 * math.pi * i / count))
                    for i in range(count)
                ]

            def _fits(ring: list[tuple[float, float]]) -> bool:
                if kind == "circle":
                    return r + hr <= w / 2 + 1e-6
                return all(
                    x0 <= x - hr and x + hr <= x0 + w and y0 <= y - hr and y + hr <= y0 + h
                    for x, y in ring
                )

            centers = _ring(stated)
            if not _fits(centers):
                # The P.C.D is a READING off the sheet; the start angle usually is not --
                # it is rarely dimensioned, and the model supplies 0 by default. A
                # symmetric pattern is drawn in one of two orientations, so the only
                # other candidate is half a pitch round. Take it ONLY if it fits AND the
                # sheet dimensions the span it produces, which is the drawing telling us
                # the angle in the way drawings actually do.
                #
                # MEASURED 2026-09-07, easy_drawing_1 sheet 1/6: "4-M8 P.C.D85" on an
                # 80 x 80 flange. At the stated 0 deg the holes land at x = +/-42.5, off a
                # plate 40 wide, and the whole pattern was refused; at 45 deg they land at
                # +/-30.05 and the sheet prints 60.1 twice. Four correct tapped holes
                # instead of none, and not one number invented.
                alt_deg = stated + 180.0 / count
                alt = _ring(alt_deg)
                span = _span_matches_a_dimension(alt, ir)
                if _fits(alt) and span is not None:
                    centers = alt
                    notes.append(f"{pid}:start_angle={alt_deg:g}_from_span_{span:g}")
                else:
                    notes.append(f"{pid}:bolt_circle_outside")
                    continue
        else:
            pat = HolePattern(
                diameter=dia, count=count, rows=max(1, rows), cols=cols or count,
                pitch_x=_num(params.get("pitch_x") or params.get("pitch")),
                pitch_y=_num(params.get("pitch_y")),
                offset_x=_num(params.get("offset_x")), offset_y=_num(params.get("offset_y")),
                centered_x=bool(params.get("centered_x")), centered_y=bool(params.get("centered_y")),
            )
            local, unresolved = solve_hole_centers(pat, width=w, height=h)
            if unresolved or not local:
                notes.append(f"{pid}:{unresolved[0] if unresolved else 'unplaceable'}")
                continue
            centers = [(x0 + x, y0 + y) for x, y in local]
        source = _expanded_position_source(
            printed, count=count, pcd=pcd if pcd and pcd > 0 else None,
            pitch=_num(params.get("pitch_x") or params.get("pitch")),
            centred=bool(params.get("centered_x") or params.get("centered_y")),
        )
        uneven = _angles_contradict_even_spacing(ocr_text or "", count) if pcd and pcd > 0 else []
        if uneven:
            # The count and the P.C.D. are read; the ANGLES the sheet states are not the
            # ones an even ring has, so every place on the ring is this kernel's guess.
            source = "callout_layout"
            meta_uneven = dict(ir.get("metadata") or {}) if isinstance(ir.get("metadata"), dict) else {}
            meta_uneven["pcd_angles_uneven"] = {"pattern": pid, "count": count, "stated": uneven}
            ir = {**ir, "metadata": meta_uneven}
            notes.append(f"{pid}:angles_uneven")
        for i, (x, y) in enumerate(centers, start=1):
            added.append({"kind": "hole", "id": f"{pid}_h{i}", "center": [round(x, 3), round(y, 3)],
                          "diameter": dia, "position_source": source})
        notes.append(f"{pid}:expanded={len(centers)}")
    if not added:
        return ir, notes
    out = dict(ir)
    out["features"] = [*feats, *added]
    meta = dict(out.get("metadata") or {}) if isinstance(out.get("metadata"), dict) else {}
    meta["pattern_expansion"] = {"added": len(added), "notes": notes}
    out["metadata"] = meta
    return out, notes
