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
#:
#: `：` and `:` joined the set 2026-09-12, measured the same way `$` was. 7098-TN's only
#: hole callout prints as `3-：24.5` -- the ring of the φ read as a colon -- so the sheet
#: stated three Ø24.5 bores and every φ-anchored reader saw a drawing with no holes at
#: all. Swept across 439 job OCR texts in the corpus, `n-[colon]d` matches that one
#: callout and nothing else: no second reading, false or true. A colon is a labelling
#: mark in Japanese (`材質：SS400`) and that is a WORD before it, never a count and a
#: dash -- which is why this is safe anchored and would not be bare.
PHI_OCR_MISREADS = "O$：:"

#: Character class for an ANCHORED position — after an explicit `n-` count separator.
PHI_CLASS_ANCHORED = f"[{PHI_UNAMBIGUOUS}{PHI_OCR_MISREADS}]"

#: Alternation for a BARE position — a symbol standing on its own before a number.
#:
#: `O` IS here and `$` is NOT, and that split is measured rather than tidy.
#:
#: Swept across the corpus 2026-09-10. Bare `$` scored about one in three: it read
#: normaldrawing_1's "$13" correctly as φ13, and it also made a φ1 out of
#: "$1：+!+77-9" on 3d_3_1 and a φ3 on a sheet whose second callout is φ10. Bare `O`
#: produced no false reading anywhere in the corpus — its guard is stronger, because
#: refusing a preceding letter eliminates "No.", "NO" and "no", which is the whole of
#: what a capital O sits next to in these fax headers. A `$` has no such neighbourhood:
#: it turns up in OCR noise with nothing before it.
#:
#: A diameter invented from garbage is worse than a diameter missed — it can be assigned
#: to a hole and cut. So `$` is admitted only where a count prefix already establishes
#: that a callout is being read, which is PHI_CLASS_ANCHORED.
#: `の` is the exception inside the "unambiguous" set. Glued to its digits -- `の59`,
#: `2×3-の6` -- it is what a fax makes of a handwritten φ, and that reading is measured
#: (test_ja_ocr_phi_as_no_and_grid_callout). Standing on its own it is the most common
#: particle in Japanese, and any sentence can end with it just before a number:
#: MEASURED 2026-09-11 on KS-225, "ご注文の際は見積り時の        20267//27" -- the note
#: "attach the quotation drawing when ordering" followed by a misread date stamp -- was
#: read as φ20267, and a 270 x 240 plate the vision model had sized correctly was
#: promoted to a twenty-metre disk. So bare `の` must touch the digit it qualifies.
PHI_BARE = (
    f"(?:[{PHI_UNAMBIGUOUS.replace('の', '')}]"
    r"|の(?=\d)"
    r"|(?<![A-Za-z])O)"
)
