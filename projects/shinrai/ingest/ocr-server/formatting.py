"""Pure OCR_API_SPEC formatting — NO engine imports (Mac-testable).

Maps PaddleOCR 2.x ``ocr.ocr()`` page output to the LiteParse OCR_API_SPEC
response items: {text, bbox:[x1,y1,x2,y2] pixels top-left, confidence,
polygon: [[x,y]×4] TL→TR→BR→BL}. The polygon forwards Paddle's raw quad so
LiteParse can recover vertical/sideways JA text (D6).
"""
from __future__ import annotations

from typing import Any


def _to_list(v: Any) -> Any:
    return v.tolist() if hasattr(v, "tolist") else v


def format_paddle2_page(page_result: Any) -> list[dict]:
    """PaddleOCR 2.x page result: ``[[poly(4x2), (text, score)], ...]``
    (or None when nothing detected) → OCR_API_SPEC items."""
    out: list[dict] = []
    if not page_result:
        return out
    for det in page_result:
        try:
            poly_raw, rec = det[0], det[1]
            text = str(rec[0])
            confidence = float(rec[1])
        except (TypeError, IndexError, ValueError):
            continue
        if not text:
            continue
        poly = _to_list(poly_raw)
        if not (isinstance(poly, (list, tuple)) and len(poly) == 4 and all(len(p) == 2 for p in poly)):
            continue
        polygon = [[float(p[0]), float(p[1])] for p in poly]
        xs = [p[0] for p in polygon]
        ys = [p[1] for p in polygon]
        bbox = [min(xs), min(ys), max(xs), max(ys)]
        if not (bbox[0] < bbox[2] and bbox[1] < bbox[3]):
            continue
        confidence = min(max(confidence, 0.0), 1.0)
        out.append({"text": text, "bbox": bbox, "confidence": confidence, "polygon": polygon})
    return out


def normalize_language(language: str) -> str:
    """ISO 639-1 (the spec) → Paddle lang codes. Our deployment is JA-first;
    ``auto`` is passed through for the route's two-engine selection; unknown
    codes fall through verbatim (Paddle errors → 400 at the route)."""
    aliases = {
        "ja": "japan",
        "jpn": "japan",
        "en": "en",
        "eng": "en",
        "zh": "ch",
        "ko": "korean",
    }
    return aliases.get(language.lower(), language.lower())


# ── auto language selection ──────────────────────────────────────────────
# PaddleOCR-japan does not read Latin text: it transliterates glyphs into
# kana/kanji lookalikes ("macro avg" → "MaCrO コVB", "0.608" → "ō.608") and
# still reports HIGH confidence, so confidence alone cannot pick the engine.
# The reliable signal is the SCRIPT of what came back — a page the JA model
# returned with essentially no kana/kanji was never Japanese.
_CJK_RANGES = (
    (0x3040, 0x30FF),  # hiragana + katakana
    (0x3400, 0x4DBF),  # CJK unified ext A
    (0x4E00, 0x9FFF),  # CJK unified
    (0xF900, 0xFAFF),  # CJK compatibility ideographs
    (0xFF66, 0xFF9F),  # halfwidth katakana
)
# A JA page is overwhelmingly kana/kanji; a Latin page mis-read by the JA model
# still sprinkles lookalikes, hence a floor rather than zero.
#
# 0.05 was far too tight. A real dealer price list came back 0.0506 — six
# THOUSANDTHS over — so the second pass never ran and the user read "エD-!" and
# "12円間" where the page says "HD-1" and blank. The ratio is a cheap hint, not
# the decision: LATIN_MIN_COVERAGE below is what actually protects a Japanese
# page, because the Latin engine cannot read kana and returns far less text,
# which is rejected. So the hint can be generous.
LATIN_PAGE_CJK_MAX = 0.30
# The Latin engine must actually cover the page — a detector that finds far
# less text than the JA pass is a failed read, not a better one.
LATIN_MIN_COVERAGE = 0.6


def _is_cjk(ch: str) -> bool:
    code = ord(ch)
    return any(lo <= code <= hi for lo, hi in _CJK_RANGES)


def items_text_length(items: list[dict]) -> int:
    """Total recognized characters, whitespace excluded."""
    return sum(len("".join(str(i.get("text", "")).split())) for i in items)


def cjk_ratio(items: list[dict]) -> float:
    """Share of recognized non-space characters that are Japanese script."""
    text = "".join("".join(str(i.get("text", "")).split()) for i in items)
    if not text:
        return 0.0
    return sum(1 for ch in text if _is_cjk(ch)) / len(text)


def prefers_latin_engine(items: list[dict]) -> bool:
    """True when the JA pass returned a page that is not Japanese."""
    if not items or not items_text_length(items):
        return False
    return cjk_ratio(items) < LATIN_PAGE_CJK_MAX


def pick_latin_result(primary: list[dict], latin: list[dict]) -> tuple[list[dict], bool]:
    """Keep the Latin read only when it covers the page. Returns (items, used_latin)."""
    primary_len = items_text_length(primary)
    latin_len = items_text_length(latin)
    if not latin_len:
        return primary, False
    if primary_len and latin_len < primary_len * LATIN_MIN_COVERAGE:
        return primary, False
    return latin, True


# ── English: the Latin engine's characters with the primary engine's word spacing ─────────────────────────────────────
# The Latin ("en") engine reads whole LINES and loses the spaces ("30November2026", "pumpunits") and mangles numbers; the primary
# ("japan") engine detects WORD boxes and keeps the spacing but misreads characters (P0-2026, 0f). The server holds both reads of the
# page, so the Latin text keeps its characters and receives the spaces the primary word boxes show. Measured: see
# tests/test_ocr_fusion.py and docs/pipelines/ingest.md.
import difflib
import re

_NO_SPLIT_NEXT_TO = set("@/\\_-")
_ADDRESS = re.compile(r"@|://|\bwww\.|/[^/\s]+/", re.IGNORECASE)
FUSE_MIN_RATIO = 0.75


def _inside(inner: list, outer: list) -> bool:
    cx, cy = (inner[0] + inner[2]) / 2, (inner[1] + inner[3]) / 2
    return outer[0] <= cx <= outer[2] and outer[1] <= cy <= outer[3]


def _may_split(raw: str, at: int) -> bool:
    """May a space go between raw[at-1] and raw[at]? Never inside a number, an e-mail address, a URL or a code."""
    left, right = raw[at - 1], raw[at]
    if left.isspace() or right.isspace():
        return False
    if left in _NO_SPLIT_NEXT_TO or right in _NO_SPLIT_NEXT_TO:
        return False
    if left.isdigit() and right.isdigit():
        return False
    if left in "$€£¥#" or right in "%":
        return False
    if (left.isdigit() and right in ",.") or (left in ",." and right.isdigit()):
        return False
    s = at
    while s > 0 and not raw[s - 1].isspace():
        s -= 1
    e = at
    while e < len(raw) and not raw[e].isspace():
        e += 1
    return not _ADDRESS.search(raw[s:e])


def _respace(latin_text: str, words: list[str]) -> str:
    """`latin_text` with a space wherever the primary read's word boundaries fall (and the Latin read has none)."""
    squashed = []
    where = []
    for i, ch in enumerate(latin_text):
        if not ch.isspace():
            squashed.append(ch.lower())
            where.append(i)
    lstr = "".join(squashed)
    pwords = ["".join(w.split()).lower() for w in words]
    pstr = "".join(pwords)
    if len(pwords) < 2 or not lstr or not pstr:
        return latin_text
    sm = difflib.SequenceMatcher(None, pstr, lstr, autojunk=False)
    if sm.ratio() < FUSE_MIN_RATIO:
        return latin_text
    blocks = [b for b in sm.get_matching_blocks() if b.size > 0]
    cuts: set[int] = set()
    p = 0
    for w in pwords[:-1]:
        p += len(w)
        for n, b in enumerate(blocks):
            if b.a < p < b.a + b.size:  # both neighbouring characters agree: the boundary maps exactly
                cuts.add(b.b + (p - b.a))
                break
            if b.a + b.size <= p and n + 1 < len(blocks) and p <= blocks[n + 1].a:
                # the boundary sits in the gap between two agreeing runs; equal gaps in both reads = a one-for-one misread, so the
                # boundary keeps its distance from the next agreeing run
                nxt = blocks[n + 1]
                if nxt.a - (b.a + b.size) == nxt.b - (b.b + b.size) and nxt.a - p <= 3:
                    cuts.add(nxt.b - (nxt.a - p))
                    break
    out = latin_text
    for q in sorted(cuts, reverse=True):
        if 0 < q < len(lstr):
            at = where[q]
            if at > 0 and _may_split(out, at):
                out = out[:at] + " " + out[at:]
    return out


def fuse_spacing(latin: list[dict], primary: list[dict]) -> list[dict]:
    """Latin items with the primary engine's word spacing applied. Boxes, confidences, order and polygons are the Latin read's."""
    out: list[dict] = []
    for item in latin:
        words = sorted((p for p in primary if _inside(p["bbox"], item["bbox"])), key=lambda p: p["bbox"][0])
        text = _respace(str(item.get("text", "")), [str(w.get("text", "")) for w in words]) if len(words) > 1 else item.get("text", "")
        text = _fix_pipes(str(text), words)
        out.append({**item, "text": text} if text != item.get("text") else item)
    return out



# A pipe BETWEEN alphanumerics ("INV0|CE") is a misread of a letter, never writing. When the primary engine read that same word
# confidently and the two are plainly the same word, its reading replaces the Latin token. A table's own "|" separators (tokens of
# their own, with spaces around) are never touched.
_PIPE_IN_WORD = re.compile(r"[A-Za-z0-9][|¦][A-Za-z0-9]")
PIPE_FIX_MIN_CONF = 0.9
PIPE_FIX_MIN_RATIO = 0.6


def _fix_pipes(text: str, words: list[dict]) -> str:
    tokens = text.split(" ")
    if not _PIPE_IN_WORD.search(text) or len(tokens) != len(words):
        return text
    changed = False
    for i, (tok, w) in enumerate(zip(tokens, words)):
        reading = str(w.get("text", ""))
        if (
            _PIPE_IN_WORD.search(tok)
            and float(w.get("confidence", 0.0)) >= PIPE_FIX_MIN_CONF
            and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9\-'.&/]*", reading)
            and difflib.SequenceMatcher(None, tok.lower(), reading.lower()).ratio() >= PIPE_FIX_MIN_RATIO
        ):
            tokens[i] = reading
            changed = True
    return " ".join(tokens) if changed else text

# ── currency whose thousands separators were dropped or turned into full stops ("$1.284000.00" for "$1,284,000.00") ──────────────
_CURRENCY = re.compile(r"([$€£¥])(\d[\d.,]*)\.(\d{2})(?![\d])")


def repair_currency(text: str) -> str:
    """Regroup the integer part of a currency amount whose separators were misread. Only an amount that is plainly broken is touched:
    a `.` or `,` run that does not form 3-digit groups, or a group of more than three digits after a separator. A clean amount
    ("$4,250.00", "$4250.00", "$98.50") and anything without a currency symbol ("1.5%", "v1.2.3", dates) is returned unchanged."""

    def fix(m: re.Match[str]) -> str:
        sym, whole, cents = m.group(1), m.group(2), m.group(3)
        parts = re.split(r"[.,]", whole)
        if len(parts) == 1:
            return m.group(0)  # no separators: "$4250.00" is valid as it stands
        clean = parts[0] and len(parts[0]) <= 3 and all(len(p) == 3 for p in parts[1:]) and "." not in whole
        if clean:
            return m.group(0)  # "$4,250.00" / "$1,275,000.00"
        digits = "".join(parts)
        if not digits or len(digits) > 15 or any(not p for p in parts):
            return m.group(0)
        return f"{sym}{int(digits):,}.{cents}"

    return _CURRENCY.sub(fix, text)


# ── punctuation the OCR glued to the next word ("month.Questions", "each,a", "(24)months", "1.Overview", "Contact:billing") ─────
# The Latin engine reads a line as one string. Where it drops the space after punctuation the words beside it are unsearchable.
# Rules are deliberately narrow: a label colon needs a capitalised word, a full stop needs a capital after it, and a token that is
# an address, a URL or a path is never touched.
_LABEL_COLON = re.compile(r"^([A-Z][A-Za-z]{2,}):(?=[A-Za-z$\d])(?!//)")
_GLUE_RULES = (
    (re.compile(r"(?<=[a-z]{3})([.,;])(?=[A-Z][a-z])"), r"\1 "),  # month.Questions
    (re.compile(r"(?<=[a-z]{2}),(?=[A-Za-z])"), ", "),  # each,a
    (re.compile(r"(?<=[a-z0-9]{2})\)(?=[A-Za-z]{2})"), ") "),  # (24)months
    (re.compile(r"(?<=[a-z0-9]{2});(?=[A-Za-z])"), "; "),  # 2026;split
    (re.compile(r"(?<=\d)\.(?=[A-Z][a-z])"), ". "),  # 1.Overview
    (re.compile(r"(?<=[a-z]{2}):(?=[A-Z][a-z])"), ": "),  # to:Shristy
    (re.compile(r"(?<=\d):(?=[A-Za-z]{3})"), ": "),  # 504:gateway   (10:30pm is digits after the colon: untouched)
    (re.compile(r"(?<=\d),(?=[A-Za-z]{2})"), ", "),  # 555-0137,extension
    (re.compile(r"(?<=\)):(?=[A-Za-z])"), ": "),  # (Confidentiality):neither
)
_COLON_BEFORE_CURRENCY = re.compile(r"(?<=[A-Za-z]{2}):(?=[$€£¥])")  # "due:$1,284" never occurs naturally
_AT_BEFORE_CURRENCY = re.compile(r"(?<=[A-Za-z0-9])@(?=[$€£¥]\d)")
_DOTTED_IDENTIFIER = re.compile(r"\w\.\w+\.\w")
_ADDRESS_LIKE = re.compile(r"@|://|\bwww\.|[/\\]|^mailto:", re.IGNORECASE)


def respace_punctuation(text: str) -> str:
    """Insert the space the OCR dropped after punctuation. Idempotent; never touches an address, URL or path."""
    parts = re.split(r"(\s+)", text)
    for i, tok in enumerate(parts):
        if not tok or tok.isspace():
            continue
        tok = _LABEL_COLON.sub(lambda m: f"{m.group(1)}: ", tok)
        tok = _COLON_BEFORE_CURRENCY.sub(": ", tok)
        tok = _AT_BEFORE_CURRENCY.sub(" @ ", tok)  # "pump@$4250.00": "@" before an amount is "at", never an e-mail
        # an address / URL / path, or a dotted identifier (file.Name.txt, a.B.C), is never respaced
        if not _ADDRESS_LIKE.search(tok) and not _DOTTED_IDENTIFIER.search(tok):
            for pat, rep in _GLUE_RULES:
                tok = pat.sub(rep, tok)
        parts[i] = tok
    return "".join(parts)
