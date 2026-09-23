"""§4.2 2c — the 24-treatment grid and contact-sheet batching.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

24 named treatments, always. 8 page-level + 16 region-level. Each treatment
× 2 engines = 48 calls per page, independent of region count: region crops
are composited into one contact sheet per (treatment, engine).

A crop is the ink-snapped cluster bbox. Snapping is a property of the crop
function — a tight engine box that clipped a leading digit still yields the
whole cluster.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from drawing_pipeline.ocr.regions import _overlaps, _union

TREATMENTS: tuple[str, ...] = (
    "t1_original",
    "t2_clahe",
    "t3_denoised",
    "t4_deskewed",
    "t5_otsu",
    "t6_sauvola",
    "t7_esrgan",
    "t8_swinir",
    "t9_tight_native",
    "t10_padded_native",
    "t11_tight_x2",
    "t12_tight_x4",
    "t13_tight_x3",
    "t14_tight_x3_clahe",
    "t15_tight_x3_otsu",
    "t16_tight_x3_sauvola",
    "t17_morph_close",
    "t18_tight_x3_deskew",
    "t19_rot_m2",
    "t20_rot_p2",
    "t21_tight_x3_esrgan",
    "t22_tight_x3_swinir",
    "t23_padded_x3",
    "t24_inverted",
)

PAGE_TREATMENTS = TREATMENTS[:8]
REGION_TREATMENTS = TREATMENTS[8:]
ENGINES = ("paddle", "paddle_en", "uocr")

#: The rungs Unlimited-OCR reads. PaddleOCR reads every rung, always.
#:
#: THE TWO ENGINES DO NOT COST THE SAME AND THE DIFFERENCE IS NOT SMALL.
#: Measured on this box, one page, identical work: PaddleOCR answers a call in
#: **0.34 s**; Unlimited-OCR takes **12.5 s**. So UOCR is ~97% of a page's wall
#: time and the whole grid's cost is, in practice, UOCR's rung count.
#:
#: It is generative, and a contact sheet of crops with little readable text
#: makes it run its decoder to the token cap rather than return early --
#: measured at 1,219 chars per request against a 2048-token cap, i.e. saturated.
#: Capping the cap is bounded by what a real page legitimately needs (~870
#: chars), so the remaining lever is how many rungs it reads. A full 20-rung
#: corpus pass measured ~3.7 days; these 8 bring it to ~1.5.
#:
#: CHOSEN FOR SPREAD, NOT FOR ORDER. The point of the grid is that agreement
#: survives INDEPENDENT transforms, so a subset of near-identical rungs would be
#: worth much less than its count suggests. These cover baseline, deskew,
#: binarisation, padding, upscale, upscale+binarise, upscale+deskew and
#: inversion, across both the page and region families.
#:
#: Paddle keeps all 20 because at 0.34 s it is effectively free, so its own
#: self-consistency profile is undiminished -- and that profile is what settles
#: a region when the two engines disagree.
UOCR_TREATMENTS: tuple[str, ...] = (
    "t1_original",
    "t4_deskewed",
    "t5_otsu",
    "t10_padded_native",
    "t13_tight_x3",
    "t15_tight_x3_otsu",
    "t18_tight_x3_deskew",
    "t24_inverted",
)

_ENGINES_ON = {True: ENGINES, False: ("paddle", "paddle_en")}


def engines_for(treatment: str) -> tuple[str, ...]:
    """Which engines read this rung. Paddle: all. UOCR: `UOCR_TREATMENTS`."""
    return _ENGINES_ON[treatment in UOCR_TREATMENTS]


_DUMMY_SIZE = (10, 8)


def calls_per_page() -> int:
    return sum(len(engines_for(treatment)) for treatment in TREATMENTS)


def snap_to_clusters(
    box: tuple[float, ...], clusters: tuple[dict, ...]
) -> tuple[float, float, float, float]:
    hit = tuple(item["bbox"] for item in clusters if _overlaps(box, item["bbox"]))
    return _SNAP[len(hit) > 0](box, hit)


def _snapped(box, hit):
    return _union(hit)


def _as_given(box, hit):
    return box


_SNAP = {True: _snapped, False: _as_given}


def contact_sheet(
    sizes: tuple[tuple[int, int], ...], *, separator: int = 16
) -> dict:
    tiles = []
    x = 0
    height = 0
    for index, (width, height_i) in enumerate(sizes):
        tiles.append({"index": index, "x": x, "y": 0, "w": width, "h": height_i})
        x += width + separator
        height = max(height, height_i)
    width = _SHEET_W[len(sizes) > 0](x, separator)
    return {"tiles": tuple(tiles), "width": width, "height": height, "separator": separator}


def _sheet_width(x: int, separator: int) -> int:
    return x - separator


def _zero(x: int, separator: int) -> int:
    return 0


_SHEET_W = {True: _sheet_width, False: _zero}

#: The longest side a sheet may have. It is the DETECTOR's own limit
#: (`det_limit_side_len`, 2880 in this deployment), and that is the whole point:
#: an OCR server resizes whatever it is sent so the long side fits, so a sheet
#: longer than this is silently scaled DOWN before a single character is read.
#:
#: Measured on a real page, 55 regions, the single-row layout:
#:     t13_tight_x3 sheet = 36723 x 1515 -> the server scales it by 0.08x
#: so the x3 upscale rung was delivering a net 0.24x DOWNSCALE. The rung that
#: exists to buy resolution was destroying it, which is a correctness fault and
#: not a cost one -- and it is why those rungs kept coming back empty.
MAX_SIDE = 2880

#: The most PIXELS a sheet may carry. Effectively off, and the reason is worth
#: keeping because it cost two wrong turns.
#:
#: Probing the engines with a NEARLY BLANK image showed what looked like a hard
#: area cliff on Unlimited-OCR -- 3.12 Mpx in 1.08 s, 4.00 Mpx in 27.34 s -- so
#: sheets were bounded at 3.0 Mpx. End to end on a real page that was SLOWER
#: (680 s against 625 s), because the probe was measuring the wrong thing.
#:
#: Re-probed at a FIXED image size with increasing text:
#:      1 line,    13 chars ->  1.42 s
#:     15 lines,  428 chars ->  7.31 s
#:     30 lines, 1275 chars -> 27.09 s
#:     50 lines, 2721 chars -> 27.24 s   <- identical; a generation cap
#: Unlimited-OCR is a generative model and its cost tracks the TEXT IT EMITS.
#: A page's text is fixed, so splitting it across more sheets cannot reduce the
#: work -- it only multiplies per-call overhead. Measured: 48 calls 523 s,
#: 104 calls 625 s, 198 calls 680 s. Fewer, larger sheets win, bounded only by
#: the side limit that stops PaddleOCR resizing them.
MAX_AREA = 10**12


def contact_sheets(
    sizes: tuple[tuple[int, int], ...],
    *,
    separator: int = 16,
    max_side: int = MAX_SIDE,
    max_area: int = MAX_AREA,
) -> tuple[dict, ...]:
    """Shelf-pack the tiles into as many bounded sheets as they need.

    One row was wrong twice over. The tallest tile set the height of every
    column, so 75% of the sheet was padding -- 13.8 Mpx of crops became 55.6 Mpx
    of image -- and the strip was so long the server crushed it.

    Packed into shelves at the detector's own limit the same 55 crops are 13.8
    Mpx across 2 sheets and every tile ARRIVES AT ITS OWN RESOLUTION. That costs
    one extra request on the widest rungs and buys back the thing the rungs are
    for. §4.2's "48 calls per page, independent of region count" holds for the
    common page and becomes 48 + a few only where the crops genuinely do not fit.

    Order is preserved and the index is GLOBAL across sheets, so a tile is found
    by the same lookup whichever sheet it landed on.
    """
    # ONE TILE PER ROW, IN INDEX ORDER. Unlimited-OCR is a generative DOCUMENT
    # model, and a shelf-packed collage is not a document -- handed one it
    # transcribed a few crops and stopped. Measured on page 1, 34 regions,
    # t13_tight_x3, same crops both ways:
    #
    #     shelf-packed  3.1 Mpx : paddle 83 items 20/34 tiles | uocr  6 items  6/34
    #     stacked       9.9 Mpx : paddle 76 items 20/34 tiles | uocr 85 items 23/34
    #
    # UOCR goes from 6 tiles to 23 -- more than Paddle covers -- and Paddle is
    # unchanged, so nothing is traded away to get it. A stack of rows looks like
    # lines of text, which is what the model was trained to read.
    #
    # IT COSTS 3.4x ON THE UOCR RUNGS and that is not waste, it is the model
    # finally emitting text: UOCR's cost tracks the characters it produces, and
    # it is now producing 14x as many items. The pixels do grow (the widest crop
    # pads every row, which is the old one-row failure transposed) but that is
    # the smaller half of the cost.
    #
    # WIDTH-GROUPING WAS TRIED AND IS WORSE. Sorting by width to cut the padding
    # saved only 1.4 Mpx and dropped UOCR to 13/34 -- a sheet of uniformly narrow
    # crops stops looking like a page of text. Index order is kept.
    #
    # Order is free for correctness either way: a tile carries its own `index`,
    # answers are merged by that index, and `live._tile_of` finds a returned box
    # by GEOMETRY, not by position in a list.
    state = {"sheets": [[]], "y": 0}
    for index, (width, height) in enumerate(sizes):
        _BREAK[state["y"] + height > max_side and len(state["sheets"][-1]) > 0](state)
        state["sheets"][-1].append(
            {"index": index, "x": 0, "y": state["y"], "w": width, "h": height}
        )
        state["y"] += height + separator
    return tuple(
        {
            "tiles": tuple(tiles),
            "width": max((t["x"] + t["w"] for t in tiles), default=0),
            "height": max((t["y"] + t["h"] for t in tiles), default=0),
            "separator": separator,
        }
        for tiles in state["sheets"]
    )





def _new_sheet(state: dict) -> None:
    """Start a new sheet AND go back to its top: `y` is per sheet, not global."""
    state["sheets"].append([])
    state["y"] = 0


def _same_sheet(state: dict) -> None:
    return None


_BREAK = {True: _new_sheet, False: _same_sheet}


def apply(name: str, **kwargs):
    """One named rung, as pixels. Lazy so 0c never imports OpenCV."""
    from drawing_pipeline.ocr.treatments import apply as _apply

    return _apply(name, **kwargs)


#: How many calls are in flight at once.
#:
#: MEASURED: NEITHER ENGINE PARALLELISES. Sending the same request N ways:
#:     uocr    1 call 27.25 s | 2 -> 54.2 s | 4 -> 108.8 s | 8 -> 180.0 s
#:     paddle  1 call  4.05 s | 2 ->  8.1 s | 4 ->  15.9 s | 8 ->  31.3 s
#: Speedup 1.0x at every level -- both serialise internally. The only real
#: overlap is BETWEEN the two engines, because they are separate services, so
#: anything above 2 buys nothing and merely queues on the server.
#:
#: 4 is kept because it costs nothing and keeps both engines saturated even when
#: their per-call times differ. An earlier version of this comment claimed a
#: 3.8x speed-up; that number came from summing per-call durations, which
#: include SERVER-SIDE QUEUEING, so it counted waiting as work.
#:
#: THE CONSEQUENCE IS THE LADDER'S FLOOR. Wall time per page is Unlimited-OCR's
#: serialised work: 24 rungs x ~27 s at its generation cap = ~650 s, which is
#: what a real page measures (625 s). No client-side packing or thread count
#: changes that -- it is a property of running 24 rungs through one generative
#: model. Making the ladder corpus-feasible needs fewer UOCR rungs, a faster or
#: replicated sidecar, or the acceptance of ~28 h for 160 pages.
WORKERS = 4


def run_ladder(
    regions: tuple[dict, ...],
    *,
    read_page,
    read_sheet,
    variants=None,
    clusters: tuple[dict, ...] = (),
    workers: int = WORKERS,
) -> tuple[dict, ...]:
    """Every rung, both engines, concurrently -- and in a FIXED order.

    CONCURRENCY MUST NOT REACH THE OUTPUT. `pool.map` yields results in the
    order the jobs were submitted, never the order they finished, so the
    readings are assembled exactly as the serial version assembled them. The
    ladder feeds `settle`, whose answer is an argmax over these readings, and a
    result that depended on which call returned first would make the whole stage
    non-reproducible -- the property `runtime/`'s `test_same_input_same_output`
    exists to hold.

    The images are prepared BEFORE the pool, once per treatment rather than once
    per (treatment, engine): both engines read the same pixels, which is the
    whole reason their answers are comparable.
    """
    # THE GRID IS FOR A REGION THE PAGE PASS COULD NOT READ.
    graded = tuple(region for region in regions if needs_the_grid(region))
    prepared = _prepared(graded, variants, clusters)
    # A region rung may need SEVERAL sheets -- the crops are kept at their own
    # resolution, so they do not always fit one bounded image. One job per
    # sheet; the answers are merged back per (treatment, engine) before anything
    # is distributed, because `settle` expects exactly one reading per rung per
    # engine and a short row would break the grid's uniformity.
    jobs = tuple(
        (kind, treatment, engine, part)
        for kind, treatments in (("page", PAGE_TREATMENTS), ("sheet", REGION_TREATMENTS))
        for treatment in treatments
        for engine in engines_for(treatment)
        for part in range(len(prepared[kind][treatment]))
    )
    readers = {"page": read_page, "sheet": read_sheet}
    with ThreadPoolExecutor(max_workers=max(int(workers), 1)) as pool:
        answers = tuple(
            pool.map(
                lambda job: readers[job[0]](
                    job[1], job[2], prepared[job[0]][job[1]][job[3]]
                ),
                jobs,
            )
        )
    merged: dict = {}
    for (kind, treatment, engine, _part), answer in zip(jobs, answers):
        key = (kind, treatment, engine)
        merged[key] = _MERGE[kind](merged.get(key), answer)
    collected: dict[str, list] = {region["id"]: [] for region in regions}
    for kind, treatments in (("page", PAGE_TREATMENTS), ("sheet", REGION_TREATMENTS)):
        for treatment in treatments:
            for engine in engines_for(treatment):
                # Page rungs are attributed across EVERY region; sheet rungs
                # only across the ones whose crops were actually on a sheet,
                # because the tile indices are positions in that list.
                _DISTRIBUTE[kind](
                    collected, {"page": regions, "sheet": graded}[kind],
                    treatment, engine, merged[(kind, treatment, engine)]
                )
    return tuple(
        {"id": region["id"], "readings": tuple(collected[region["id"]])}
        for region in regions
    )


def needs_the_grid(region) -> bool:
    """Has the page pass already read this region?

    The region grid exists to rescue a region the whole-page pass could not
    read; `form_regions` attaches what the engines DID read as
    `engine_readings`, so a region carrying one is already answered and the
    twelve region rungs are a refinement of an answer we have.

    They are also where the cost is. MEASURED on the cached reads:
        easy_drawing_1 p2   99 regions,  40 read,  59 unread
                            crop area 0.21 Mpx total, 0.00 Mpx unread
        143-NGN p1         379 regions,  82 read, 297 unread
                            crop area 0.75 Mpx total, 0.34 Mpx unread
    The unread regions are small; the read ones carry nearly all the pixels,
    and a contact sheet is bounded by the detector's long side, so sheet
    COUNT follows area. Grading only the unread regions cuts the sheet
    pixels by ~98 % on the first page and ~55 % on the second.

    `settle` already tolerates the short row: it walks every treatment with
    `heard.get(name, {})`, so a rung a region never rode is recorded in
    `not_run` and counted out of `treatments_run` rather than silently
    treated as agreement.
    """
    return not tuple(region.get("engine_readings") or ())


def _prepared(regions, variants, clusters) -> dict:
    """Every rung's pixels, built once per treatment before anything is posted.

    A page rung is ONE image; a region rung is a TUPLE of bounded sheets. Both
    are stored as a tuple so the job list is built the same way for each.
    """
    return {
        "page": {
            treatment: (_PAGE_IMG[variants is not None](treatment, variants),)
            for treatment in PAGE_TREATMENTS
        },
        "sheet": {
            treatment: tuple(
                _SHEET[variants is not None](treatment, regions, variants, clusters)
            )
            for treatment in REGION_TREATMENTS
        },
    }


def _merge_page(previous, answer):
    """Whole-page reads concatenate; a page rung is a single call anyway."""
    return tuple(previous or ()) + tuple(answer)


def _merge_sheet(previous, answer):
    """Tile indices are GLOBAL across sheets, so the dicts never collide."""
    return {**(previous or {}), **dict(answer)}


_MERGE = {"page": _merge_page, "sheet": _merge_sheet}


def _distribute_page(collected, regions, treatment, engine, items) -> None:
    owned = _attribute(items, regions)
    for index, region in enumerate(regions):
        collected[region["id"]].append(
            {
                "treatment": treatment,
                "engine": engine,
                "text": "".join(owned.get(index, ())),
            }
        )


def _attribute(items, regions) -> dict[int, list]:
    """Each whole-page read to the ONE region it belongs to, in x order.

    It used to go to every region its box OVERLAPPED, and on a real page that
    was badly wrong: Unlimited-OCR returns a whole fax header line as one item,
    the ink splits that line into several regions, and the full string
    `2026/07/02 08:37 0369843998` was then attributed to EVERY one of them.
    Consensus is an argmax over these readings, so a region whose text is
    actually its neighbour's cannot agree with anything -- measured, 0 of 55
    regions reached consensus on that page.

    Owner is the argmax of intersection AREA -- the region most of the read
    actually sits in. No threshold: `max` needs no constant, and an item over
    nothing at all is owned by nobody rather than by everybody.
    """
    out: dict[int, list] = {}
    for item in sorted(items, key=lambda row: _box(row)[0]):
        for index in _owner(_box(item), regions):
            out.setdefault(index, []).append(item["text"])
    return out


def _box(item) -> tuple[float, float, float, float]:
    """A read with no box has no position, so it lands nowhere -- never
    everywhere. The old default was the region's OWN box, which made every
    boxless read match every region by construction."""
    return tuple(item.get("bbox") or (0.0, 0.0, 0.0, 0.0))


def _owner(box, regions) -> tuple[int, ...]:
    scored = tuple(
        (_intersection(box, region["final_bbox"]), -index)
        for index, region in enumerate(regions)
    )
    best = max(scored, default=(0.0, 0))
    return _OWNED[best[0] > 0.0](-best[1])


def _intersection(a, b) -> float:
    """Overlapping AREA, 0.0 when they do not meet."""
    wide = min(a[2], b[2]) - max(a[0], b[0])
    tall = min(a[3], b[3]) - max(a[1], b[1])
    return max(wide, 0.0) * max(tall, 0.0)


def _one_owner(index: int) -> tuple[int, ...]:
    return (index,)


def _no_owner(index: int) -> tuple[int, ...]:
    return ()


_OWNED = {True: _one_owner, False: _no_owner}


def _distribute_sheet(collected, regions, treatment, engine, tiles) -> None:
    for index, region in enumerate(regions):
        collected[region["id"]].append(
            {"treatment": treatment, "engine": engine, "text": tiles.get(index, "")}
        )


_DISTRIBUTE = {"page": _distribute_page, "sheet": _distribute_sheet}


def _treated_page(treatment: str, variants):
    from drawing_pipeline.ocr.treatments import apply as _apply

    return _apply(treatment, variants=variants)


def _no_page(treatment: str, variants):
    return None


_PAGE_IMG = {True: _treated_page, False: _no_page}


def _treated_sheet(treatment, regions, variants, clusters):
    from drawing_pipeline.ocr.treatments import apply as _apply
    from drawing_pipeline.ocr.treatments import compose_contact_sheets

    crops = tuple(
        _apply(
            treatment,
            variants=variants,
            box=region["final_bbox"],
            clusters=clusters,
        )
        for region in regions
    )
    return compose_contact_sheets(crops)


def _layout_sheet(treatment, regions, variants, clusters):
    sizes = tuple(_DUMMY_SIZE for _ in regions)
    return contact_sheets(sizes)


_SHEET = {True: _treated_sheet, False: _layout_sheet}


