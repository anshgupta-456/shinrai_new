"""§4.2 2b — one spelling so two engines can be compared.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

A tiny total function. No engineering meaning. Nothing is translated.
Every rung is a named function in STEPS; `as_text` prints each one so a
bad folding is visible without a debugger.
"""

from __future__ import annotations

import re
import unicodedata

_PHI = str.maketrans(
    {
        "Φ": "φ",
        "ϕ": "φ",
        "⌀": "φ",
        "Ø": "φ",
        "ø": "φ",
    }
)
_PUNCT = str.maketrans("、。，．", ",.,.")
_TIMES = re.compile(r"(?<=\d)\s*[xX]\s*(?=\d)")
_LANG = {True: "ja", False: "en"}
_CJK_LO = 0x3040
_CJK_HI = 0x9FFF
#: Japanese script has no inter-word space, so a space TOUCHING a CJK character
#: is an OCR artefact rather than content. Measured on a real page: Paddle and
#: Unlimited-OCR both read the same address line and differed only by one space
#: -- `株式会社かねよし御中` against `株式会社かねよし 御中` -- and that was recorded
#: as a disagreement, so two engines that agreed could not reach consensus.
#:
#: Requiring a CJK neighbour is what makes this safe. It can never join or split
#: a run of digits, so `6 60` is untouched and no two different numbers can be
#: folded into agreement -- the one failure mode normalisation could introduce.
#: And per §26 the folding is for COMPARISON only; `original_text` is kept.
_CJK_SPACE = re.compile(r"(?<=[\u3040-\u9fff])\s+|\s+(?=[\u3040-\u9fff])")


def normalize(text: str) -> dict:
    original = text
    current = text
    trace: list[tuple[str, str, str]] = []
    for name, fn in STEPS.items():
        nxt = fn(current)
        trace.append((name, current, nxt))
        current = nxt
    return {
        "original_text": original,
        "normalized_text": current,
        "language": _LANG[_has_cjk(current)],
        "trace": tuple(trace),
    }


def as_text(record: dict) -> str:
    lines = ["NORMALIZE", f"  original: {record['original_text']}"]
    lines.extend(f"  {name}: {after}" for name, _before, after in record["trace"])
    lines.append(f"  normalized: {record['normalized_text']}")
    lines.append(f"  language: {record['language']}")
    return "\n".join(lines)


def _nfkc(text: str) -> str:
    return unicodedata.normalize("NFKC", text)


def _whitespace(text: str) -> str:
    return " ".join(text.split())


def _cjk_spacing(text: str) -> str:
    """Drop whitespace adjacent to a CJK character. See `_CJK_SPACE`."""
    return _CJK_SPACE.sub("", text)


def _phi(text: str) -> str:
    return text.translate(_PHI)


def _times(text: str) -> str:
    return _TIMES.sub("×", text.replace("✕", "×"))


def _punctuation(text: str) -> str:
    return text.translate(_PUNCT)


def _plus_minus(text: str) -> str:
    spaced = " ".join(text.replace("±", " ±").split())
    return spaced.replace("± ", "±")


def _is_cjk(char: str) -> int:
    return int(_CJK_LO <= ord(char) <= _CJK_HI)


def _has_cjk(text: str) -> bool:
    return sum(map(_is_cjk, text)) > 0


STEPS = {
    "nfkc": _nfkc,
    "whitespace": _whitespace,
    "cjk_spacing": _cjk_spacing,
    "phi": _phi,
    "times": _times,
    "punctuation": _punctuation,
    "plus_minus": _plus_minus,
}
