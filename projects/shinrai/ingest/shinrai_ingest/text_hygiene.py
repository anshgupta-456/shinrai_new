"""Text hygiene for what a PDF's text layer hands us.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Overprinted ("fake bold") text: some generators draw every glyph twice, a hair apart. The text layer then reads
"PPllaacceemmeenntt BBrroocchhuurree". LiteParse merges most duplicate runs but leaves some, so words came out as
"Pllaacceemmeenntt" / "Brroocchhuurree" — unsearchable. `collapse_overprint` undoes it, conservatively:

* only ASCII letters and a little punctuation — a token with a digit is NEVER touched ("1100" is a number, not "10");
* a LONG token has to be unmistakably doubled (≥ 3 distinct doubled letters), either fully paired ("PPllaacceemmeenntt"…) or with
  the first glyph's twin lost ("Pllaacceemmeenntt": one letter, then pairs);
* short doubled tokens ("WWEE", "AATT", "--") collapse only on a line that already holds such a long token.

Whitespace is preserved exactly, so layout columns and character offsets computed afterwards stay consistent.
"""
from __future__ import annotations

import re

_PUNCT = frozenset(".,;:!?-'’\"()")
_TOKEN = re.compile(r"\S+")


def _plain(tok: str) -> bool:
    return all(c.isascii() and (c.isalpha() or c in _PUNCT) for c in tok)


def _paired(tok: str) -> bool:
    return len(tok) % 2 == 0 and all(tok[i] == tok[i + 1] for i in range(0, len(tok), 2))


def _head_single(tok: str) -> bool:
    return len(tok) % 2 == 1 and len(tok) >= 3 and all(tok[i] == tok[i + 1] for i in range(1, len(tok), 2))


def _distinct_doubled_letters(tok: str) -> int:
    start = 1 if len(tok) % 2 else 0
    return len({tok[i].lower() for i in range(start, len(tok), 2) if tok[i].isalpha()})


_CODE_EXTRA = frozenset("@_/+")


def _addressy(tok: str) -> bool:
    """ASCII letters, digits, punctuation and the few symbols of an address ("a@b.c", "x_y/z")."""
    return all(c.isascii() and (c.isalnum() or c in _PUNCT or c in _CODE_EXTRA) for c in tok)


def _strong(tok: str) -> bool:
    """Unmistakably doubled: long enough and enough different letters.

    Plain words need 3 distinct doubled letters. A token with digits or an address symbol (an e-mail address, a code) needs 4 —
    and digits alone never qualify — so "1100", "AA11BB22" and "ID 11223344" are safe."""
    if len(tok) < 6 or not (_paired(tok) or _head_single(tok)):
        return False
    if _plain(tok):
        return _distinct_doubled_letters(tok) >= 3
    return _addressy(tok) and _distinct_doubled_letters(tok) >= 4


def _collapse(tok: str) -> str:
    return tok[::2] if _paired(tok) else tok[0] + tok[1::2]


# A page with at least this many unmistakably doubled words is overprinted throughout: its numbers are doubled too.
_PAGE_EVIDENCE = 3
_DIGITS = re.compile(r"[0-9+]+")


def _doubled_number(tok: str) -> bool:
    """A fully doubled run of digits (and a leading +): "++9911", "88227733336633664400". Needs 3 distinct digits and 6+ characters."""
    return len(tok) >= 6 and _DIGITS.fullmatch(tok) is not None and _paired(tok) and len({c for c in tok[::2]}) >= 3


def page_is_overprinted(texts: list[str]) -> bool:
    """Do these text pieces (all of one page) hold enough unmistakably doubled words to call the page overprinted?"""
    return sum(1 for text in texts for t in _TOKEN.findall(text) if _strong(t)) >= _PAGE_EVIDENCE


def collapse_overprint(text: str, overprinted_page: bool | None = None) -> str:
    """Undo glyph-doubling in `text`. Returns the text unchanged when nothing in it is doubled.

    `overprinted_page` lets a caller that holds only a PIECE of a page (one text item) pass the evidence of the whole page; left as None
    it is judged from `text` itself."""
    if len(text) < 6:
        return text
    lines = text.split("\n")
    if overprinted_page is None:
        overprinted_page = page_is_overprinted(lines)
    out_lines = []
    for line in lines:
        tokens = _TOKEN.findall(line)
        flagged = any(_strong(t) for t in tokens)
        if not flagged and not (overprinted_page and any(_doubled_number(t) for t in tokens)):
            out_lines.append(line)
            continue

        def fix(m: re.Match[str]) -> str:
            tok = m.group(0)
            if _strong(tok):
                return _collapse(tok)
            if flagged and len(tok) >= 2 and _plain(tok) and _paired(tok):
                return _collapse(tok)  # a short doubled word on a line that is plainly overprinted
            if overprinted_page and _doubled_number(tok):
                return _collapse(tok)  # a phone number on a page that is plainly overprinted
            return tok

        out_lines.append(_TOKEN.sub(fix, line))
    return "\n".join(out_lines)


# Icon fonts (FontAwesome in a LaTeX résumé, Wingdings bullets) put their glyphs on C1 control codes (U+0080–U+009F) or in the
# Private Use Area. Neither is ever text a person wrote, and both show up as boxes or noise in the Files view and the index.
# Icons that sit on ordinary letters ("ï", "§") cannot be told from real text without the font, so they are left alone.
_ICON_GLYPHS = re.compile("[--]")


def strip_icon_glyphs(text: str) -> str:
    """Remove C1 control codes and Private Use Area code points; everything else is returned untouched."""
    return _ICON_GLYPHS.sub("", text) if text and _ICON_GLYPHS.search(text) else text


# ── e-mail addresses, links and decimals the layout merge pulled apart ("ce .du .ac .in", "13    .7%") ─────────────────────────────────
# LiteParse puts a space where two glyph runs sit a little apart, so a link or a decimal the PDF's text layer holds whole comes out
# split. The text layer (pdfium) is the truth for such a token: where the reading holds the same characters in the same order with
# only blanks between them, the whole token is put back. Only a token with an address symbol or a decimal point qualifies, it must
# stand alone (no letter or digit touching either end), and the blanks must stay on one line.
_ADDRESS_TOKEN = re.compile(r"[^\s]+")
_HAS_SYMBOL = re.compile(r"[@./:%]")
_MAX_ADDRESS_TOKENS = 400


def _address_candidates(native_text: str) -> list[str]:
    seen: dict[str, None] = {}
    for raw in _ADDRESS_TOKEN.findall(native_text or ""):
        tok = raw.strip(".,;:)(]['\"“”")
        if 4 <= len(tok) <= 90 and _HAS_SYMBOL.search(tok) and sum(c.isalnum() for c in tok) >= 3 and tok not in seen:
            seen[tok] = None
        if len(seen) >= _MAX_ADDRESS_TOKENS:
            break
    return list(seen)


def repair_spaced_tokens(text: str, native_text: str) -> str:
    """`text` with every e-mail address, link or decimal that the PDF's own text holds whole, but `text` holds with blanks inside, whole again."""
    if not text or not native_text:
        return text
    for tok in _address_candidates(native_text):
        pattern = re.compile(r"(?<![A-Za-z0-9])" + r"[ \t]*".join(re.escape(c) for c in tok) + r"(?![A-Za-z0-9])")

        def whole(m: re.Match[str], tok: str = tok) -> str:
            return tok if m.group(0) != tok else m.group(0)

        text = pattern.sub(whole, text)
    return text


# ── capital I read as a small l (or i): "IClCl" for "ICICI" ──────────────────────────────────────────────────────────────────────
# OCR cannot tell a capital I from a small l in a run of capitals. A word is corrected only on evidence from the same document: its
# l/i-to-I form is a word of 4+ capitals that the document also holds, spelled that way, at least twice. A word that still has a real
# lower-case letter in it is never touched. "HELlO" is left alone: "HEIIO" never appears elsewhere.
_CAPS_WORD = re.compile(r"[A-Za-z]{4,}")
_IL = {"l": "I", "i": "I"}


def capital_words(texts: list[str]) -> dict[str, int]:
    """How often each all-capitals word (4+ letters) occurs in these texts."""
    counts: dict[str, int] = {}
    for text in texts:
        for w in _CAPS_WORD.findall(text or ""):
            if w.isupper():
                counts[w] = counts.get(w, 0) + 1
    return counts


def fix_capital_il(text: str, vocab: dict[str, int]) -> str:
    """Correct words like "IClCl" to "ICICI" when the document spells that word with capital I at least twice (see above)."""
    if not text or not vocab:
        return text

    def fix(m: re.Match[str]) -> str:
        w = m.group(0)
        if w.isupper() or not any(c in "li" for c in w):
            return w
        if any(c.islower() and c not in "li" for c in w):
            return w  # a real lower-case letter in it: an ordinary word, not capitals
        cand = "".join(_IL.get(c, c) for c in w)
        if vocab.get(cand, 0) >= 2:
            return cand
        return w

    return _CAPS_WORD.sub(fix, text)


# ── logo noise at the top of a printed scan ("eanwe", "AuLnorI", "4y") ─────────────────────────────────────────────────────────────
# A logo or seal in the page header is not text, but OCR reads its shapes as short words at low confidence, and every page of the document
# then starts with junk that is indexed and searchable. MEASURED (YEIDA brochure, 2026-10-18): the logo's items were 0.52-0.69 confident,
# 2-7 characters, in the top 12-16% of the page; the page's real text has median confidence 0.95-1.00. An item is dropped only if ALL hold:
# low confidence, a few characters, no digit, in the header zone, and the page as a whole is well read (a handwritten page averages
# 0.76-0.81, where a short low-confidence word is likely real writing).
LOGO_ZONE = 0.18
LOGO_MAX_CONFIDENCE = 0.70
LOGO_MAX_CHARS = 10
LOGO_PAGE_MIN_CONFIDENCE = 0.90


def is_logo_noise(text: str, confidence: float | None, y: float, page_height: float, page_mean_confidence: float | None) -> bool:
    t = (text or "").strip()
    if confidence is None or confidence >= LOGO_MAX_CONFIDENCE or page_height <= 0 or page_mean_confidence is None:
        return False
    return (
        page_mean_confidence >= LOGO_PAGE_MIN_CONFIDENCE
        and 0 < len(t) <= LOGO_MAX_CHARS
        and not any(c.isdigit() for c in t)
        and y / page_height < LOGO_ZONE
    )


def remove_snippets(text: str, snippets: list[str]) -> str:
    """`text` without the first occurrence of each snippet; a line that held nothing else is dropped. Other spacing is left as it is."""
    if not text or not snippets:
        return text
    lines = text.split("\n")
    for snip in snippets:
        snip = snip.strip()
        if not snip:
            continue
        for k, line in enumerate(lines):
            at = line.find(snip)
            if at >= 0:
                lines[k] = line[:at] + " " * len(snip) + line[at + len(snip):]
                if not lines[k].strip():
                    del lines[k]
                break
    return "\n".join(lines)


# ── a space the scan's tight kerning lost: "toAllottees", "ifApplicable", "letter.and" ─────────────────────────────────────────────
# Both OCR engines read a narrow word space as no space (MEASURED on YEIDA page 6: "toAllottees" from the English engine AND from the
# primary one). Only two narrow patterns are repaired, on OCR text only (a born-digital page has its spaces, and code such as `toString`
# lives there): a short function word glued in front of a capitalised word, and a full stop glued to a function word.
_FUNCTION_PREFIX = re.compile(r"(?<![A-Za-z])(to|of|in|if|at|on|by|or|as|is|and|the|for|with|from)(?=[A-Z][a-z]{3,})")
_STOP_GLUED = re.compile(r"(?<=[a-z]{3})\.(?=(?:and|the|for|all|any|this|that|with|from|shall)\b)")


def fix_missing_spaces(text: str) -> str:
    if not text:
        return text
    return _STOP_GLUED.sub(". ", _FUNCTION_PREFIX.sub(r"\1 ", text))


# ── OCR items the page's merged text lost (chart tick labels "30", "25", "10") ─────────────────────────────────────────────────────
# LiteParse reads every item, then its layout merge writes the page text and can leave some out: RL notes p4 read all of 30 25 20 15 10 5
# as regions, and the page text held only 20 15 and 1 2 3 4 5. An item is "lost" when its words are not all still unused in the page
# text (counted as words, so a "5" is lost when the page text holds fewer 5s than the items do).
def lost_items(item_texts: list[str], page_text: str) -> list[str]:
    from collections import Counter

    available = Counter(page_text.split())
    lost: list[str] = []
    for text in item_texts:
        words = text.split()
        if not words:
            continue
        # A piece of a longer word the page text already holds is not lost: the "13" and ".7%" boxes of "13.7%" (measured on the TPC
        # brochure: counting them as lost appended "13 .7% 12 .7% 42 .2%" to a page whose text had every decimal whole).
        if " ".join(words) in page_text:
            continue
        need = Counter(words)
        if all(available[w] >= n for w, n in need.items()):
            available.subtract(need)
        else:
            lost.append(" ".join(words))
    return lost
