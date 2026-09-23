"""§5 — the region grid is for a region the PAGE pass could not read.

`form_regions` attaches what the engines already read as `engine_readings`,
so a region carrying one is answered; the twelve region rungs refine an
answer we have. They are also where the cost is, because a contact sheet is
bounded by the detector's long side and sheet COUNT follows crop area:

    easy_drawing_1 p2    99 regions,  40 read,  59 unread
                         crop area 0.21 Mpx total, 0.00 Mpx unread
    143-NGN p1          379 regions,  82 read, 297 unread
                         crop area 0.75 Mpx total, 0.34 Mpx unread

The unread regions are small and the read ones carry nearly all the pixels.
MEASURED end to end before this change: `143-NGN` took 30 004 s -- 8.3 hours
for two pages -- where the same page under the old collapsed regions yielded
7 OCR rows and now yields 262.
"""
from __future__ import annotations

from drawing_pipeline.ocr.consensus import settle
from drawing_pipeline.ocr.region_refiner import (PAGE_TREATMENTS,
                                                 REGION_TREATMENTS,
                                                 needs_the_grid, run_ladder)


def _region(rid, text=None, x=0.0):
    row = {"id": rid, "final_bbox": (x, 0.0, x + 50.0, 20.0)}
    if text is not None:
        row["engine_readings"] = ({"source": "paddle", "text": text,
                                   "bbox": (x, 0.0, x + 50.0, 20.0)},)
    return row


def _ladder(regions, sheet_text="SHEET"):
    graded = []

    def read_sheet(treatment, engine, sheet):
        graded.append(treatment)
        return {index: sheet_text for index in range(len(regions))}

    out = run_ladder(regions, read_page=lambda t, e, p: [],
                     read_sheet=read_sheet, workers=2)
    return {row["id"]: row["readings"] for row in out}, graded


def test_a_region_the_page_already_read_does_not_ride_the_grid():
    assert needs_the_grid(_region("unread")) is True
    assert needs_the_grid(_region("read", text="72")) is False


def test_an_unread_region_still_gets_every_rung():
    readings, _graded = _ladder((_region("u"),))
    rungs = {r["treatment"] for r in readings["u"]}
    assert set(PAGE_TREATMENTS) <= rungs
    assert set(REGION_TREATMENTS) <= rungs, "the grid must still rescue it"


def test_a_read_region_keeps_the_page_rungs_and_skips_the_sheet_rungs():
    """Delete the `needs_the_grid` filter and this goes red -- the read
    region rides all twelve region rungs again, which is where the hours
    went."""
    readings, _graded = _ladder((_region("r", text="72"),))
    rungs = {row["treatment"] for row in readings["r"]}
    assert set(PAGE_TREATMENTS) <= rungs, "the whole-page pass reaches every region"
    assert not (set(REGION_TREATMENTS) & rungs), "a read region was put on a sheet"


def test_the_skipped_rungs_are_recorded_not_counted_as_agreement():
    """`settle` walks every treatment with `heard.get(name, {})`, so a rung a
    region never rode lands in `not_run`. It must not be mistaken for a
    silent vote."""
    readings, _graded = _ladder((_region("r", text="72"),))
    head = settle(readings["r"])
    assert set(REGION_TREATMENTS) <= set(head["not_run"])
    assert head["treatments_run"] < head["treatments_available"]


def test_a_mixed_page_grades_only_the_unread_regions():
    regions = (_region("a", text="72", x=0.0), _region("b", x=80.0),
               _region("c", text="54", x=160.0), _region("d", x=240.0))
    readings, _graded = _ladder(regions)
    on_a_sheet = {rid for rid, rows in readings.items()
                  if set(REGION_TREATMENTS) & {row["treatment"] for row in rows}}
    assert on_a_sheet == {"b", "d"}


def test_the_tile_index_follows_the_graded_list_not_the_whole_page():
    """The sheet's tile indices are positions in the list whose crops were
    laid out. Distribute them across every region instead and a read
    region's neighbour collects text meant for someone else."""
    regions = (_region("a", text="72"), _region("b", x=80.0))
    readings, _graded = _ladder(regions, sheet_text="RESCUED")
    b_sheet = [row["text"] for row in readings["b"]
               if row["treatment"] in REGION_TREATMENTS]
    assert b_sheet and set(b_sheet) == {"RESCUED"}
    assert all(row["text"] != "RESCUED" for row in readings["a"])
