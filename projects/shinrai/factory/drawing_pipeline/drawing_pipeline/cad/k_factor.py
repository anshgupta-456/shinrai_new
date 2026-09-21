"""K-factor table. Versioned data, not a buried constant.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Source: Machinery's Handbook air-bend K for low-carbon steel.
SPCC/SPHC ≈ 0.41 at R/T ≈ 1, trending toward 0.45 as R/T grows.
Version: 2026-09-18.
"""

SOURCE = "Machinery's Handbook, air-bend K for low-carbon steel (SPCC/SPHC); aluminium lower at the same R/T"
VERSION = "2026-09-18"

# (R/T upper bound, K). First matching upper wins.
SPHC = (
    (0.6, 0.33),
    (1.0, 0.41),
    (2.0, 0.43),
    (3.0, 0.45),
    (99.0, 0.50),
)
AL = (
    (0.6, 0.25),
    (1.0, 0.33),
    (2.0, 0.38),
    (3.0, 0.41),
    (99.0, 0.45),
)

TABLE = {
    "SPHC": SPHC,
    "SPCC": SPHC,
    "mild": SPHC,
    "AL": AL,
    "aluminium": AL,
    "aluminum": AL,
    "A5052": AL,
}


def lookup(material, rt):
    """K for this material at this R/T. Total: a ratio past the table CLAMPS.

    MEASURED 2026-09-21: this was `hits[0]` on a tuple that is empty for any
    R/T above 99, and `sheetmetal` reaches it with `radius / thickness` — so a
    radius misread as `R120` on a `t1.0` sheet raised `IndexError` and ended
    the document. That is the same partial function as `standards._band`, on
    the 曲げ path, which is the core of what this factory quotes.

    Clamping is the right answer here and `None` is not: K rises with R/T and
    flattens, and the last row IS that asymptote (0.50 steel, 0.45 aluminium).
    Beyond the table the physics has already stopped changing, so the final
    band is a reading rather than a guess."""
    rows = TABLE.get(material) or TABLE["SPHC"]
    hits = tuple(k for hi, k in rows if rt <= hi)
    return {True: lambda: hits[0], False: lambda: rows[-1][1]}[len(hits) > 0]()
