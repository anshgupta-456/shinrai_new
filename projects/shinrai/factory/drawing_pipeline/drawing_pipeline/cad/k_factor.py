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
    rows = TABLE.get(material) or TABLE["SPHC"]
    hits = tuple(k for hi, k in rows if rt <= hi)
    return hits[0]
