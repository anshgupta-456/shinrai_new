"""Holes the model counted are a reading: no cap and no layout cuts them to fewer than the sheet supports.

MEASURED 2026-11-26 by running the same corpus on two GPUs (192.168.30.206 and .53, same model, same code):
the model's answers differed slightly, and two deterministic steps turned a CORRECT answer into a wrong part.

* 074-260302-7013-DUY's 18 x 500 strip: the model listed all 7 holes (alternating Ø10/Ø7, pitch 80). The
  sheet's text says only `φ7` and `φ10`, so the feature cap expected 2, allowed 6, and cut the 7 to 2 --
  blind to the `80` pitch chain the model read, the chain the pitch layout itself trusts.
* 182-260302-1823-NAM page 2: a Ø30 centre hole and four Ø5.5 corner holes, placed right. The pitch layout
  built a 2-cell "chain" from the small numbers bound to h1/h2 and deleted three of them: its guard against
  shrinking read holes only recognised holes with NO position source, and every model hole is now stamped
  `vlm_proposed`.
"""
from __future__ import annotations

import copy

from factory_kernel.feature_cap import cap_features
from factory_kernel.hole_normalize import layout_placeholder_holes_from_pitch_dims


def _strip(n_holes: int, pitch_dims: int) -> dict:
    holes = [{"kind": "hole", "id": f"h{i + 1}", "center": [9.0, 500.0 - 80.0 * i], "diameter": 10.0 if i % 2 == 0 else 7.0}
             for i in range(n_holes)]
    dims = [{"type": "linear", "id": "h_total", "value": 500, "target": "plate.h"},
            {"type": "linear", "id": "d1", "value": 10, "target": "h1"},
            {"type": "linear", "id": "d2", "value": 7, "target": "h2"}]
    dims += [{"type": "linear", "id": f"p{i + 1}", "value": 80, "target": "h1"} for i in range(pitch_dims)]
    return {"units": "mm", "view": "front",
            "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 18, "height": 500}],
            "ops": [{"kind": "extrude", "profile": "plate", "height": 4.5, "op": "add"}],
            "features": holes, "dimensions": dims, "clarify": [], "metadata": {}}


def _holes(ir: dict) -> list:
    return [f for f in ir["features"] if f.get("kind") == "hole"]


def test_the_7013_strip_keeps_all_seven_holes_its_pitch_chain_supports() -> None:
    out, rep = cap_features(_strip(7, 7), ocr_text="φ7 φ10")
    assert len(_holes(out)) == 7 and rep.dropped_overrun == 0
    assert any("pitch 80" in e for e in rep.evidence)


def test_without_the_pitch_chain_the_cap_still_trims_to_the_callouts() -> None:
    out, rep = cap_features(_strip(7, 0), ocr_text="φ7 φ10")
    assert len(_holes(out)) == 2 and rep.dropped_overrun == 5


def test_a_pitch_chain_never_supports_more_holes_than_fit_on_the_plate() -> None:
    # 40 holes on a 500 mm strip "justified" by an 80 mm pitch: at most 7 fit, so it is still a runaway
    ir = _strip(7, 7)
    ir["features"] = [{"kind": "hole", "id": f"h{i + 1}", "center": [9.0, 10.0 + 12.0 * i], "diameter": 7.0}
                      for i in range(40)]
    out, rep = cap_features(ir, ocr_text="φ7 φ10")
    assert len(_holes(out)) == 7 and rep.dropped_overrun == 33


def test_a_value_read_once_is_not_a_chain() -> None:
    # one `80` would "imply" 2 holes; the sheet states one, so one is what the cap keeps
    out, rep = cap_features(_strip(7, 1), ocr_text="φ10")
    assert len(_holes(out)) == 1


def _page2() -> dict:
    """182-260302-1823-NAM page 2 as the model answered it on .53, after the shared normalizer."""
    holes = [("c1", 30.0, [36, 27]), ("h1", 5.5, [5, 7]), ("h2", 5.5, [67, 7]), ("h3", 5.5, [5, 47]),
             ("h4", 5.5, [67, 47])]
    dims = [(72, "plate.w"), (54, "plate.h"), (8, "plate.t"), (30, "c1"), (5.5, "h1"), (7, "h1"), (7, "h2"),
            (5, "h1"), (5, "h2"), (3, "plate")]
    return {"units": "mm", "view": "front",
            "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 72, "height": 54}],
            "ops": [{"kind": "extrude", "profile": "plate", "height": 8.0, "op": "add"}],
            "features": [{"kind": "hole", "id": i, "diameter": d, "center": c, "position_source": "vlm_proposed"}
                         for i, d, c in holes],
            "dimensions": [{"type": "linear", "id": f"d{k}", "value": v, "target": t} for k, (v, t) in enumerate(dims)],
            "clarify": [], "metadata": {}}


def test_holes_the_model_placed_are_not_deleted_by_a_shorter_chain() -> None:
    ir = _page2()
    out, notes = layout_placeholder_holes_from_pitch_dims(copy.deepcopy(ir), ocr_text="")
    assert len(_holes(out)) == 5
    assert sorted((h["id"], tuple(h["center"])) for h in _holes(out)) == sorted(
        (h["id"], tuple(h["center"])) for h in _holes(ir))


def test_the_pipelines_own_midline_stand_ins_may_still_be_laid_onto_a_chain() -> None:
    # nine even stand-ins on the midline; the sheet's chain 74 | 80 | 80 | 74 places three
    ir = {"units": "mm", "view": "front",
          "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 308, "height": 145}],
          "ops": [{"kind": "extrude", "profile": "plate", "height": 3.2, "op": "add"}],
          "features": [{"kind": "hole", "id": f"h{i + 1}", "diameter": 13.0, "center": [30.0 * (i + 1), 72.5],
                        "position_source": "midline_default"} for i in range(9)],
          "dimensions": [{"type": "linear", "id": f"c{k}", "value": v, "target": "h1"}
                         for k, v in enumerate((74, 80, 80, 74))],
          "clarify": [], "metadata": {}}
    out, _notes = layout_placeholder_holes_from_pitch_dims(ir, ocr_text="")
    assert 2 <= len(_holes(out)) < 9
