"""How OCR spells the symbols on a drawing when it cannot read them.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

WHY THIS IS ONE MODULE. The diameter alphabet was written out four times, in three
modules, with four different contents:

    merge._RE_DIAMETER          φ Φ ø Ø の  (+ DIA, D=)
    hole_pattern._COUNT_DIA     ø Ø Φ φ の
    reasoner._COUNT_RE          φ ø Φ ⌀
    reasoner._DIA_RE            φ ø Φ ⌀

No two agreed. `⌀` was a diameter to the reasoner and a stray character to everyone
else; `の` was a diameter to merge and not to the reasoner. A symbol known to one reader
and not another means the same callout is a HOLE in one place and a bare number in the
next, and nothing fails — the hole simply disappears and an outline dimension appears in
its stead. That is not a bug you find by reading a log.

MEASURED 2026-09-10, normaldrawing_1: the sheet calls out 4-φ13 and 2-φ10 and the OCR
returns "$13" and "$3". No reader knew `$`, so the part lost its holes.

THE TWO CONTEXTS, and why there are two constants.

`O` and `$` are not diameter symbols. They are what a bad fax makes of one, and both are
ordinary characters elsewhere: "No. 1393" and "No. 5334" are in this corpus's own fax
headers, and "US$50" is a price. So they are safe only where something else already
establishes that a callout is being read:

* ANCHORED — the symbol follows an explicit count separator, as in `4-φ13`. Nothing can
  reach it accidentally, so the full alphabet applies.
* BARE — the symbol stands alone before a number, as in `φ13`. Here `O` must be refused
  after a letter (or "NO 5334" is a hole) and `$` after a letter or digit (or "US$50"
  is). The unambiguous symbols need no guard.

Case is deliberate throughout: a lowercase `o` is a letter in ordinary words and is never
a hole.
"""
from __future__ import annotations

#: Symbols that can only mean "diameter" — safe in any context.
PHI_UNAMBIGUOUS = "φΦøØの⌀"

#: What OCR substitutes for φ on a poor scan. Ordinary characters elsewhere, so these are
#: only ever used where the context already says a callout is being read.
PHI_OCR_MISREADS = "O$"

#: Character class for an ANCHORED position — after an explicit `n-` count separator.
PHI_CLASS_ANCHORED = f"[{PHI_UNAMBIGUOUS}{PHI_OCR_MISREADS}]"

#: Alternation for a BARE position — a symbol standing on its own before a number.
#: Each misread carries the guard that keeps it out of prose and prices.
PHI_BARE = (
    f"(?:[{PHI_UNAMBIGUOUS}]"
    r"|(?<![A-Za-z])O"
    r"|(?<![A-Za-z0-9])[$])"
)
