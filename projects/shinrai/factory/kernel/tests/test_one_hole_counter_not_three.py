"""How many holes the sheet states is one question, and it gets one answer.

MEASURED 2026-09-12 on an 80 x 80 flange. Three counters existed:
`verify._expected_feature_count`, `feature_cap.expected_hole_count`, and
`constraint_graph._expected_holes`. The first two had already been taught that a callout
is a STATEMENT about the part rather than an occurrence in a string -- the doc lane
writes a structured section and then glosses it, so `4-M8` and `4-M5` each appear on
several lines. The third had not, and returned 12 where the others returned 8.

That number is not academic. `_repair_hole_count` exists to satisfy the VERIFIER's count
and asked the graph for it, so it laid out twelve holes in a row to meet a total the
verifier never asked for -- and, the count being "met", the job shipped quote-ready.

`feature_cap.expected_hole_count` carries the note from the second time this happened:
"asked here through the same helpers so the two counters cannot drift apart again". This
is the third, and the drift is now impossible by construction rather than by discipline.
"""
from __future__ import annotations

import pytest

from factory_kernel.constraint_graph import _expected_holes
from factory_kernel.feature_cap import expected_hole_count
from factory_kernel.verify import _expected_feature_count

# The flange's doc-lane text, trimmed to the lines that name a callout.
FLANGE = (
    "*   Location: Centered (P.C.D85 indicates the pitch circle diameter for the 4-M8 holes).\n"
    "*   **4-M8 Taps:** Located on the corners.\n"
    "*   **4-M5 Taps:** Located inside the M8 holes.\n"
    "*   **M8 Holes:** Located at distance 62 from center.\n"
    "*   **M5 Holes:** Located at distance 60.1 from center.\n"
)


def test_the_flange_states_eight_holes_however_you_ask() -> None:
    assert _expected_feature_count(FLANGE) == 8
    assert expected_hole_count(FLANGE)[0] == 8
    assert _expected_holes(FLANGE) == 8, "the graph counter drifted again"


@pytest.mark.parametrize("text", [
    FLANGE,
    "4-φ7",
    "2-Ø6 (2 x Ø6)  2-M5用皿モミ",
    "4-φ3.4 4-φ8.4",
    "2-6.6キリ",
    "4-R3",                       # radii are not holes
    "3-M12  3-Φ12長穴",
    "PLATE 80 x 80 t8",           # states none
    "",
])
def test_the_graph_counter_agrees_with_the_authority(text: str) -> None:
    """Whatever the sheet says, the two must not disagree -- that is the whole rule."""
    assert _expected_holes(text) == _expected_feature_count(text), text


def test_a_gloss_is_not_a_second_statement() -> None:
    """The specific drift: the same callout written twice is still one callout."""
    assert _expected_holes("4-M8") == _expected_holes("4-M8 ... 4-M8 Taps ... 4-M8") == 4


def test_a_radius_is_still_not_a_hole() -> None:
    assert _expected_holes("4-R3") == 0
