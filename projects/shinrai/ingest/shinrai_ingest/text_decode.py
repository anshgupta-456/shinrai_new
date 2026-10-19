"""Bytes → text for plain-text-family files, decoded by what they are rather than assumed to be UTF-8.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Japanese offices still produce Shift-JIS (Windows: cp932), EUC-JP, ISO-2022-JP and UTF-16 text every day. Decoding them as UTF-8
with "replace" gave mojibake ("�Ɩ��ϑ��_��") in the index, and the old CSV decoder tried `shift_jis` (which rejects Windows extensions
such as ① ㈱ 﨑) and read EUC-JP as Shift-JIS half-width katakana.

Order of decision:
  1. a byte-order mark (UTF-8 / UTF-16 / UTF-32) is authoritative;
  2. UTF-16 without a BOM: NUL bytes sitting on one parity (ASCII digits and newlines inside CJK text give them away);
  3. ISO-2022-JP (it announces itself with an ESC sequence);
  4. strict UTF-8 — valid UTF-8 is authoritative (random legacy bytes almost never form it);
  5. otherwise every strict legacy candidate (cp932, euc_jp, cp1252) is decoded and SCORED for plausibility, and the best wins.
Nothing here raises: the last resort is UTF-8 with replacement, so a mangled file is read badly rather than 500ing.
"""
from __future__ import annotations

import codecs
import re

_LEGACY = ("cp932", "euc_jp", "cp1252")


def _score(text: str, enc: str) -> float:
    """Plausibility of `text` as real writing, 0..1 (higher is better). Half-width katakana and replacement/control characters,
    which is what a wrong Japanese guess produces, cost a lot."""
    if not text:
        return 0.0
    good = 0.0
    kana = 0
    for ch in text:
        o = ord(ch)
        if ch in "\n\r\t" or 0x20 <= o < 0x7F:
            good += 1.0
        elif 0x3040 <= o <= 0x30FF:  # hiragana, katakana
            good += 1.0
            kana += 1
        elif 0x4E00 <= o <= 0x9FFF or 0x3000 <= o <= 0x303F or 0xFF01 <= o <= 0xFF60 or 0x2010 <= o <= 0x203B:
            good += 1.0
        elif 0xFF61 <= o <= 0xFF9F:  # half-width katakana: what EUC-JP looks like when read as Shift-JIS
            good -= 3.0
        elif o == 0xFFFD or o < 0x20 or 0x7F <= o < 0xA0:
            good -= 5.0
        elif 0xE000 <= o <= 0xF8FF:  # private use: user-defined cp932 areas, not writing
            good -= 1.0
        elif 0xA0 <= o <= 0x24F:  # Latin-1 supplement / Latin Extended: accented letters
            good += 0.5
        else:
            good += 0.3
    score = good / len(text)
    # A Japanese decoding with no kana at all is far more likely Western text that happens to form valid double-byte pairs.
    if enc in ("cp932", "euc_jp") and kana == 0:
        score *= 0.7
    return score


def _utf16_parity(data: bytes) -> str | None:
    """'utf-16-le' / 'utf-16-be' when NUL bytes cluster on one parity (≥ 2 NULs, ≥ 2 % of the bytes, ≥ 75 % on one side (一 U+4E00 puts a NUL on the other))."""
    if len(data) < 4 or len(data) % 2:
        return None
    nuls = data.count(0)
    if nuls < 2 or nuls < len(data) * 0.02:
        return None
    odd = data[1::2].count(0)  # high byte of little-endian ASCII
    even = data[0::2].count(0)
    if odd >= nuls * 0.75:
        return "utf-16-le"
    if even >= nuls * 0.75:
        return "utf-16-be"
    return None


def decode_text(data: bytes) -> str:
    """Decode a text file's bytes. Never raises."""
    if not data:
        return ""
    if data.startswith(codecs.BOM_UTF8):
        return data[3:].decode("utf-8", errors="replace")
    if data.startswith((codecs.BOM_UTF32_LE, codecs.BOM_UTF32_BE)):
        try:
            return data.decode("utf-32")
        except UnicodeError:
            pass
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        try:
            return data.decode("utf-16")
        except UnicodeError:
            pass
    parity = _utf16_parity(data)
    if parity:
        try:
            return data.decode(parity)
        except UnicodeError:
            pass
    if b"\x1b$B" in data or b"\x1b$@" in data or b"\x1b(J" in data:
        try:
            return data.decode("iso2022_jp")
        except UnicodeError:
            pass
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        pass
    best: tuple[float, str] | None = None
    for enc in _LEGACY:  # on a tie the earlier (Japanese-first) candidate wins
        try:
            text = data.decode(enc)
        except UnicodeError:
            continue
        s = _score(text, enc)
        if best is None or s > best[0] + 1e-9:
            best = (s, text)
    return best[1] if best else data.decode("utf-8", errors="replace")


# ── HTML ─────────────────────────────────────────────────────────────────────
_CHARSET = re.compile(rb"charset\s*=\s*[\"']?\s*([A-Za-z0-9_\-:.]+)", re.IGNORECASE)
_ALIASES = {
    "shift_jis": "cp932", "shift-jis": "cp932", "sjis": "cp932", "x-sjis": "cp932", "x_sjis": "cp932", "ms932": "cp932",
    "windows-31j": "cp932", "cp932": "cp932", "ms_kanji": "cp932", "csshiftjis": "cp932",
    "euc-jp": "euc_jp", "eucjp": "euc_jp", "x-euc-jp": "euc_jp", "ujis": "euc_jp",
    "iso-2022-jp": "iso2022_jp", "iso2022jp": "iso2022_jp", "jis": "iso2022_jp",
}


def sniff_html_charset(head: bytes) -> str | None:
    """The Python codec name an HTML document declares in its first 4 KB (`<meta charset=…>` or `http-equiv … charset=…`), else None."""
    m = _CHARSET.search(head[:4096])
    if not m:
        return None
    name = m.group(1).decode("ascii", "ignore").lower()
    if name in _ALIASES:
        return _ALIASES[name]
    try:
        return codecs.lookup(name).name.replace("-", "_")
    except LookupError:
        return None


def decode_html(data: bytes) -> str:
    """HTML bytes → text, honouring the document's own charset declaration when it decodes the bytes, else `decode_text`."""
    if data.startswith((codecs.BOM_UTF8, codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return decode_text(data)
    declared = sniff_html_charset(data)
    if declared:
        try:
            return data.decode(declared)
        except (UnicodeError, LookupError):
            pass
    return decode_text(data)
