"""§4.2 2c — 24 treatments, 48 readings, crops do not bisect a glyph."""
from __future__ import annotations

from drawing_pipeline.ocr.region_refiner import (
    TREATMENTS,
    calls_per_page,
    contact_sheet,
    engines_for,
    run_ladder,
    snap_to_clusters,
)


def test_the_grid_is_twenty_four_named_treatments() -> None:
    assert len(TREATMENTS) == 24
    assert TREATMENTS[0] == "t1_original"
    assert TREATMENTS[12] == "t13_tight_x3"
    assert TREATMENTS[23] == "t24_inverted"
    assert len(set(TREATMENTS)) == 24


def test_contact_sheet_keeps_calls_at_48_for_any_region_count() -> None:
    posted: list[tuple[str, str]] = []

    def read_page(treatment: str, engine: str, image=None):
        posted.append((treatment, engine))
        return ()

    def read_sheet(treatment: str, engine: str, sheet: dict):
        posted.append((treatment, engine))
        return {i: "" for i in range(len(sheet["tiles"]))}

    regions = (
        {"id": "r1", "final_bbox": (0.0, 0.0, 10.0, 10.0), "cluster_refs": ("g1",)},
        {"id": "r2", "final_bbox": (20.0, 0.0, 40.0, 10.0), "cluster_refs": ("g2",)},
        {"id": "r3", "final_bbox": (50.0, 0.0, 80.0, 10.0), "cluster_refs": ("g3",)},
    )
    out = run_ladder(regions, read_page=read_page, read_sheet=read_sheet)
    # 24 Paddle (every rung) + 8 UOCR (`UOCR_TREATMENTS`) = 32. The number is
    # incidental; the PROPERTY under test is that it does not move with the
    # region count -- three regions cost the same as three hundred, because the
    # crops are composited into one contact sheet per (treatment, engine).
    # TWO ANCHORS, DELIBERATELY. The computed form cross-checks the job list
    # against `engines_for` and catches the two desyncing. But it moves with
    # `engines_for`, so if THAT broke, both sides would move together and this
    # would still pass -- which is exactly how a hardcoded ("paddle", "uocr")
    # dropped the Latin engine's readings while its own test stayed green. The
    # absolute number pins the configuration itself: 24 rungs x 2 cheap Paddle
    # engines + 8 UOCR rungs = 56. Changing it should take a deliberate edit.
    expected = sum(len(engines_for(t)) for t in TREATMENTS)
    assert expected == 56, f"engine/rung configuration changed: {expected}"
    assert calls_per_page() == expected
    assert len(posted) == expected
    assert len(out) == 3
    assert all(len(item["readings"]) == expected for item in out)


def test_snap_does_not_bisect_a_cluster() -> None:
    cluster = {"id": "six", "bbox": (0.0, 0.0, 90.0, 20.0)}
    clipped = (30.0, 0.0, 90.0, 20.0)
    assert snap_to_clusters(clipped, (cluster,)) == (0.0, 0.0, 90.0, 20.0)


def test_contact_sheet_tiles_map_back_by_index() -> None:
    sheet = contact_sheet(((10, 8), (12, 8), (14, 8)), separator=16)
    assert len(sheet["tiles"]) == 3
    assert sheet["tiles"][0]["x"] == 0
    assert sheet["tiles"][1]["x"] == 10 + 16
    assert sheet["tiles"][2]["x"] == 10 + 16 + 12 + 16


_THREE = (
    {"id": "a", "final_bbox": (0.0, 0.0, 100.0, 20.0)},
    {"id": "b", "final_bbox": (120.0, 0.0, 220.0, 20.0)},
    {"id": "c", "final_bbox": (240.0, 0.0, 340.0, 20.0)},
)


def _texts(items):
    out = run_ladder(
        _THREE,
        read_page=lambda t, e, i: items,
        read_sheet=lambda t, e, sheet: {},
    )
    return {r["id"]: r["readings"][0]["text"] for r in out}


def test_a_wide_read_lands_in_one_region_not_every_region():
    """The defect that made consensus impossible on a real page.

    Unlimited-OCR returns a whole fax header line as ONE item; the ink splits
    that line into several regions. Attributing by overlap gave the full string
    `2026/07/02 08:37 0369843998` to every region it crossed, so each region's
    text was mostly its neighbours' -- 0 of 55 regions reached consensus.
    """
    wide = ({"text": "2026/07/02 08:37", "bbox": (10.0, 0.0, 330.0, 20.0)},)
    got = _texts(wide)
    assert sum(1 for t in got.values() if t) == 1, got
    assert got["b"] == "2026/07/02 08:37", "the region it MOSTLY sits in owns it"


def test_each_read_goes_to_the_region_it_mostly_sits_in():
    items = (
        {"text": "AAA", "bbox": (5.0, 2.0, 95.0, 18.0)},
        {"text": "BBB", "bbox": (125.0, 2.0, 215.0, 18.0)},
        {"text": "CCC", "bbox": (245.0, 2.0, 335.0, 18.0)},
    )
    assert _texts(items) == {"a": "AAA", "b": "BBB", "c": "CCC"}


def test_reads_inside_one_region_join_in_x_order():
    items = (
        {"text": "12", "bbox": (60.0, 2.0, 90.0, 18.0)},
        {"text": "4-", "bbox": (10.0, 2.0, 40.0, 18.0)},
    )
    assert _texts(items)["a"] == "4-12", "sorted by x, not by arrival"


def test_a_read_over_nothing_is_owned_by_nobody():
    """Owned by nobody, never by everybody."""
    got = _texts(({"text": "stray", "bbox": (500.0, 500.0, 520.0, 520.0)},))
    assert got == {"a": "", "b": "", "c": ""}


def test_a_read_with_no_box_has_no_position_and_lands_nowhere():
    """The old default was the REGION's own box, so a boxless read matched
    every region by construction."""
    got = _texts(({"text": "nowhere"},))
    assert got == {"a": "", "b": "", "c": ""}


def test_engine_boxes_merge_the_regions_they_span():
    """§2d: tokenisation differences vanish because both engines' boxes resolve
    to the same CLUSTERS, therefore the same region.

    A region set built from ink alone can be finer than what an engine reads in
    one go. Passing the engine boxes in is what makes a wide read correspond to
    a single region instead of straddling three.
    """
    from drawing_pipeline.ocr.regions import form_regions

    clusters = (
        {"id": "g1", "bbox": (0.0, 0.0, 100.0, 20.0)},
        {"id": "g2", "bbox": (120.0, 0.0, 220.0, 20.0)},
    )
    ink_only = form_regions(paddle=(), uocr=(), clusters=clusters)
    assert len(ink_only) == 2

    spanning = ({"text": "4-φ12", "bbox": (10.0, 0.0, 210.0, 20.0)},)
    merged = form_regions(paddle=(), uocr=spanning, clusters=clusters)
    assert len(merged) == 1, "the read spans both clusters, so they are one region"
    assert set(merged[0]["cluster_refs"]) == {"g1", "g2"}

