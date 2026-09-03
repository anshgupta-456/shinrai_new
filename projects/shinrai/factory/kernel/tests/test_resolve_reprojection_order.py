"""The drawing's ink is asked BEFORE an edge is committed — and only where the rule is
guessing.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

§6 / §10. The seam is ``resolve(ir, view_scorer=...)`` → ``_apply_dimensions`` →
``_pick_edge``. Four properties keep it honest:

* no scorer is byte-identical to today — production passes ``None`` everywhere the
  emitters resolve, and the seam must be inert there;
* the scorer is NOT consulted when provenance already decides — the resolver must not
  become a search over the ink for whatever fits, and re-projection is not cheap;
* a scorer that raises never fails the job — the ink's opinion is advisory;
* where the rule IS guessing, the ink can overrule it in both directions.
"""
from __future__ import annotations

import pytest

from factory_kernel.ir import parse_sketch_ir
from factory_kernel.resolve import materialize_dimensions, resolve


def _ir(width: float, dims: list[dict]):
    parsed = parse_sketch_ir({
        "units": "mm",
        "view": "front",
        "entities": [
            {"kind": "rect", "id": "plate", "corner": [0, 0], "width": width, "height": 120.0}
        ],
        "dimensions": dims,
        "ops": [{"kind": "extrude", "profile": "plate", "height": 6.0}],
    })
    assert parsed.ir is not None, parsed.errors
    return parsed.ir


DECIDED_BY_EVIDENCE = [
    {"type": "linear", "id": "w", "value": 495.0, "target": "plate.w", "source": "vlm"},
    {"type": "linear", "id": "ocr_w", "value": 991.0, "target": "plate.w",
     "source": "extent_guess"},
]
# A vision plate at 360 with ONE much-smaller vlm callout: the rule keeps 360 (the
# mis-bound-detail guard). This is the branch where the ink is asked.
KEEP_BRANCH = [
    {"type": "linear", "id": "w", "value": 80.0, "target": "plate.w", "source": "vlm"},
]
# Two equal-evidence candidates, neither near the entity: the rule says "larger".
TIE_BRANCH = [
    {"type": "linear", "id": "w", "value": 300.0, "target": "plate.w", "source": "vlm"},
    {"type": "linear", "id": "w2", "value": 200.0, "target": "plate.w", "source": "vlm"},
]


def _prefers(target_width: float):
    """A scorer whose only opinion is 'the plate is target_width wide'."""
    def scorer(candidate) -> float:
        return 1.0 if abs(candidate.entities[0].width - target_width) < 1e-9 else 0.1
    return scorer


def test_no_scorer_is_byte_identical_to_today() -> None:
    for width, dims in ((991.0, DECIDED_BY_EVIDENCE), (360.0, KEEP_BRANCH), (1.0, TIE_BRANCH)):
        ir = _ir(width, dims)
        assert resolve(ir).rects[0].width == resolve(ir, view_scorer=None).rects[0].width


def test_the_scorer_is_not_consulted_when_the_evidence_already_decides() -> None:
    def explode(_candidate) -> float:
        raise AssertionError("the ink must not be asked here")

    model = resolve(_ir(991.0, DECIDED_BY_EVIDENCE), view_scorer=explode)
    assert model.rects[0].width == 495.0


def test_a_scorer_that_explodes_never_fails_the_job() -> None:
    def boom(_candidate) -> float:
        raise RuntimeError("cv2 fell over")

    # The keep branch asks the ink; the ink dies; the deterministic answer stands.
    assert resolve(_ir(360.0, KEEP_BRANCH), view_scorer=boom).rects[0].width == 360.0


def test_the_ink_can_overrule_the_keep_branch_in_either_direction() -> None:
    assert resolve(_ir(360.0, KEEP_BRANCH), view_scorer=_prefers(80.0)).rects[0].width == 80.0
    assert resolve(_ir(360.0, KEEP_BRANCH), view_scorer=_prefers(360.0)).rects[0].width == 360.0


def test_the_ink_can_overrule_the_larger_wins_tie_break() -> None:
    assert resolve(_ir(1.0, TIE_BRANCH)).rects[0].width == 300.0
    assert resolve(_ir(1.0, TIE_BRANCH), view_scorer=_prefers(200.0)).rects[0].width == 200.0


def test_a_tie_in_the_ink_is_not_an_opinion() -> None:
    assert resolve(_ir(360.0, KEEP_BRANCH), view_scorer=lambda _c: 0.5).rects[0].width == 360.0


def test_the_scorer_sees_a_candidate_with_that_edge_decided() -> None:
    """Each candidate handed to the scorer has the edge SET and its competing
    dimensions removed, so resolving it inside the scorer cannot re-open the choice."""
    seen: list[tuple[float, int]] = []

    def spy(candidate) -> float:
        seen.append((candidate.entities[0].width, len(candidate.dimensions)))
        return 0.1

    resolve(_ir(360.0, KEEP_BRANCH), view_scorer=spy)
    assert sorted(w for w, _ in seen) == [80.0, 360.0]
    assert all(n == 0 for _, n in seen), "the competing plate.w dims must be stripped"


def test_the_scorer_budget_is_respected(monkeypatch) -> None:
    import factory_kernel.resolve as r

    monkeypatch.setattr(r, "_SCORER_MAX_CALLS", 1)
    calls = {"n": 0}

    def counting(_candidate) -> float:
        calls["n"] += 1
        return 1.0

    # Two options would need two calls; the budget allows one, so the ink is not asked.
    assert resolve(_ir(360.0, KEEP_BRANCH), view_scorer=counting).rects[0].width == 360.0
    assert calls["n"] == 0


def test_materialize_dimensions_commits_what_the_ink_chose() -> None:
    data = _ir(360.0, KEEP_BRANCH).model_dump()
    out = materialize_dimensions(data, view_scorer=_prefers(80.0))
    assert out["entities"][0]["width"] == 80.0
