"""軸 names a shaft only when it is not part of a word meaning something else.

MEASURED 2026-09-25 on 143-260702-6003-CAD: a 45 x 23 x 3 aluminium plate called
`軸受ホルダースペーサ` (a bearing-holder spacer), for a `2軸剥離試験機` (a 2-axis peel
tester), was classified a shaft -- `topology_mismatch` (hard) in verify, and a shaft is what
Pipeline A revolves.
"""
from __future__ import annotations

from engineering_parser.part_family import PartFamily, classify_part_family
import factory_conductor  # noqa: F401 -- imported to prove no cycle
import factory_kernel.reasoner  # noqa: F401 -- imported to prove no cycle
from factory_kernel.verify import _SHAFT_KEYWORDS

_PLATE = "軸受ホルダースペーサ  AL  t=3.0\n2軸剥離試験機\n45\n23\n2-M2.2\n"


def test_a_bearing_holder_for_a_two_axis_machine_is_not_a_shaft() -> None:
    assert _SHAFT_KEYWORDS.search(_PLATE) is None
    assert classify_part_family(_PLATE) != PartFamily.SHAFT


def test_axis_words_are_not_shafts() -> None:
    for text in ("X軸 Y軸", "同軸度 0.02", "軸方向の寸法", "軸線"):
        assert _SHAFT_KEYWORDS.search(text) is None, text


def test_a_shaft_is_still_a_shaft() -> None:
    for text in ("SUS304 軸 φ30 キー溝", "駆動軸", "回転軸 S45C", "軸径 φ20"):
        assert _SHAFT_KEYWORDS.search(text) is not None, text


def test_a_fit_tolerance_is_not_a_shaft() -> None:
    """MEASURED 2026-09-25 on 029-260623-8555-SK: an h7 fit on a set of plates."""
    text = "* 軸公差 (Shaft Tolerance): h7\n* **Precision:** H7 (shaft), H7 (hole).\n"
    assert _SHAFT_KEYWORDS.search(text) is None
    assert classify_part_family(text) != PartFamily.SHAFT
    assert _SHAFT_KEYWORDS.search("stepped shaft, S45C") is not None
    assert _SHAFT_KEYWORDS.search("Shaft: SUS304 φ20") is not None
