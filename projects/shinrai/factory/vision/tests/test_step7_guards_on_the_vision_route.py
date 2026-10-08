"""Three guards on the vision route (audit 2026-09-24, step 7).

* D6 -- the self-consistency rename turned an undeclared SLOT's `.w/.h` into the plate's
  size, silencing `dimension_target_missing`. A root that is cut or placed is a feature.
* E7 -- on a disk, centreless bolt holes were given the filler [0,0], the disk centre, so
  the first of four equal holes became a "bore" and three were solved on the ring.
* E3 -- a repair that verified better with fewer features dropped them silently.
"""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
for p in (HERE.parent, HERE.parent.parent / "kernel"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import factory_pipeline as fp  # noqa: E402
from extract_sketch import _place_holes_on_circle_profile  # noqa: E402
from factory_kernel.standing_notes import standing_notes  # noqa: E402
from ir_self_consistency import rebind_attribute_targets  # noqa: E402


def _answer(dims, ops_extra=()):
    return {
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 150, "height": 80}],
        "dimensions": dims,
        "features": [],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 3.2}, *ops_extra],
    }


def test_a_slot_that_is_cut_keeps_its_own_name() -> None:
    doc = _answer(
        [{"type": "linear", "id": "sw", "value": 40, "target": "slot.w"},
         {"type": "linear", "id": "sh", "value": 12, "target": "slot.h"}],
        ops_extra=[{"kind": "extrude", "profile": "slot", "height": 3.2, "op": "cut"}],
    )
    out, rewrites = rebind_attribute_targets(doc)
    assert rewrites == []
    assert [d["target"] for d in out["dimensions"]] == ["slot.w", "slot.h"]


def test_a_slot_that_is_placed_keeps_its_own_name() -> None:
    doc = _answer([{"type": "linear", "id": "sw", "value": 40, "target": "slot.w"},
                   {"type": "linear", "id": "sy", "value": 30, "target": "slot.y"}])
    out, rewrites = rebind_attribute_targets(doc)
    assert "slot.w" in [d["target"] for d in out["dimensions"]]


def test_a_real_naming_slip_is_still_renamed() -> None:
    doc = _answer([{"type": "linear", "id": "t", "value": 3.2, "target": "p.t"},
                   {"type": "linear", "id": "w", "value": 150, "target": "p.w"}])
    out, rewrites = rebind_attribute_targets(doc)
    assert sorted(d["target"] for d in out["dimensions"]) == ["plate.t", "plate.w"]


def _disk_with(holes):
    ents = [{"kind": "circle", "id": "disk", "center": [0.0, 0.0], "diameter": 128.0}]
    data = {"entities": ents, "features": holes, "dimensions": [], "clarify": []}
    return data, ents


def test_four_equal_centreless_bolt_holes_are_four_on_the_ring() -> None:
    holes = [{"kind": "hole", "id": f"h{i}", "center": [0.0, 0.0], "diameter": 10.0} for i in range(4)]
    data, ents = _disk_with(holes)
    _place_holes_on_circle_profile(data, ents, holes, unplaced_ids={id(h) for h in holes})
    assert all(h["center"] != [0.0, 0.0] for h in holes), [h["center"] for h in holes]


def test_a_real_bore_the_model_placed_is_kept() -> None:
    bore = {"kind": "hole", "id": "bore", "center": [0.0, 0.0], "diameter": 32.0}
    bolts = [{"kind": "hole", "id": f"h{i}", "center": [0.0, 0.0], "diameter": 10.0} for i in range(4)]
    holes = [bore, *bolts]
    data, ents = _disk_with(holes)
    _place_holes_on_circle_profile(data, ents, holes, unplaced_ids={id(h) for h in bolts})
    assert bore["center"] == [0.0, 0.0]
    assert all(h["center"] != [0.0, 0.0] for h in bolts)


def test_a_repair_that_loses_features_says_how_many() -> None:
    before = {"features": [{"kind": "hole", "id": f"h{i}"} for i in range(3)], "metadata": {}}
    after = {"features": [], "metadata": {}}
    out = fp._declare_features_dropped(before, after)
    assert out["metadata"]["features_dropped_by_repair"] == 3
    assert "features_dropped_by_repair" in [n["code"] for n in standing_notes(out)]
    same = fp._declare_features_dropped(before, before)
    assert "features_dropped_by_repair" not in same["metadata"]


def test_the_unbuildable_repair_skips_the_count_and_size_operators() -> None:
    import inspect

    src = inspect.getsource(fp.repair_unbuildable_geometry)
    assert 'skip=frozenset({"hole_count", "dimension_match"})' in src
    assert "_declare_features_dropped(" in src
