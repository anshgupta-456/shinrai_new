"""§4.2 2d — candidate boxes become regions by ink identity.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Three sources always: Paddle, Unlimited-OCR, glyph clusters. A box is the
set of clusters it overlaps (area > 0). Two boxes that resolve to the same
cluster set are the same region — union-find, not a ratio. There is no
overlap-ratio constant in this module.

A cluster with no engine box still forms a region: that is the callout
neither engine read at whole-page resolution.
"""

from __future__ import annotations

from itertools import islice, takewhile

#: `paddle_en` is PaddleOCR's LATIN engine, a third reader on the same server.
#: It was first assumed to contribute nothing here, on the reasoning that both
#: Paddle engines share a detector so its boxes would be a subset of the
#: Japanese engine's. MEASURED, that is false: on page 1 of
#: `013-260303-4586-HT` the JA engine returns 59 boxes and the Latin engine 29,
#: of which only 22 land on a JA box at all. **Seven are positions
#: nothing else proposed** -- text the JA engine's recogniser dropped entirely
#: rather than merely garbled. Left out, those seven become regions only if the
#: ink lane happens to find them.
SOURCES = ("paddle", "paddle_en", "uocr", "ink_cluster")
_SOURCE_ORDER = ("paddle", "paddle_en", "uocr", "ink_cluster", "pdftext")


def form_regions(
    *,
    paddle: tuple[dict, ...] = (),
    paddle_en: tuple[dict, ...] = (),
    uocr: tuple[dict, ...] = (),
    clusters: tuple[dict, ...] = (),
    pdftext: tuple[dict, ...] = (),
) -> tuple[dict, ...]:
    cluster_list = [dict(item) for item in clusters]
    tagged = tuple(
        (source, item)
        for source, items in (
            ("paddle", paddle),
            ("paddle_en", paddle_en),
            ("uocr", uocr),
            ("pdftext", pdftext),
        )
        for item in items
        if _is_a_box(item.get("bbox"))
    )
    for source, item in tagged:
        hits = _hits(item["bbox"], cluster_list)
        cluster_list.extend(_orphan(source, item, hits))
    parent = list(range(len(cluster_list)))
    attached: dict[int, list[tuple[str, dict]]] = {i: [] for i in range(len(cluster_list))}
    for source, item in tagged:
        hits = _positioned(_hits(item["bbox"], cluster_list))
        _link(parent, hits)
        for index in hits:
            attached[index].append((source, item))
    groups: dict[int, list[int]] = {}
    for index in range(len(cluster_list)):
        groups.setdefault(_root(parent, index), []).append(index)
    return tuple(_region(members, cluster_list, attached) for members in groups.values())


def _orphan(source: str, item: dict, hits: tuple[int, ...]) -> tuple[dict, ...]:
    return _ORPHAN[len(hits) == 0](source, item)


def _make_orphan(source: str, item: dict) -> tuple[dict, ...]:
    """An engine box with no ink cluster under it is still a region.

    The id is derived from WHERE the box is, never from `id(item)`. A Python
    memory address made the same input produce different `cluster_refs` on every
    run -- measured, two processes, same box: `box_paddle_2466536338752` then
    `box_paddle_2092331087168` -- which is exactly what `runtime/`'s
    `test_same_input_same_output` exists to prevent, and it defeats the content
    cache and any resumed run at the same time.
    """
    box = item["bbox"]
    return (
        {
            "id": "box_%s_%05d_%05d" % (source, int(box[1]), int(box[0])),
            "bbox": box,
            "from": source,
        },
    )


def _no_orphan(source: str, item: dict) -> tuple[dict, ...]:
    return ()


_ORPHAN = {True: _make_orphan, False: _no_orphan}


#: How many ink clusters ONE reading may speak for.
#:
#: Union-find merges every cluster a reading's box overlaps, and that is the
#: feature: `SUS304 No1 t8` is one printed line sitting on three clusters,
#: and merging them reconstructs the line. It is also single linkage, so a
#: box that covers the sheet merges the sheet.
#:
#: Unlimited-OCR is a DOCUMENT parser -- it returns `<table><tr><td …>`
#: markup for a whole page, and its "bbox" is the page body, not a word. Fed
#: to a union-find that is not a reading at all; it is an instruction to
#: collapse the drawing.
#:
#: MEASURED across 876 readings on 8 cached pages:
#:     paddle      406 readings, spans at most  2 clusters
#:     paddle_en   386 readings, spans at most  3
#:     uocr         84 readings, spans up to  104
#: On `easy_drawing_1` page 1 a single uocr block at 78.6 % of the sheet
#: joined 104 of 112 clusters, and the page left Stage 2 as SEVEN regions,
#: one of them 65 % of the page carrying every number the sheet prints in
#: one string with one page-sized box. Nothing downstream could then tie a
#: number to a dimension line, so `scale` fell through to the printed 尺度
#: — which on that sheet is wrong: it prints 1:1.5 while the plate measures
#: 6.63 px/mm on both axes independently.
#:
#: The gap is 3 to 7 with nothing in it. This is a general rule, not an
#: engine name, so a bad paddle box is caught by the same sentence. A
#: reading over the cap takes no part in forming regions — it neither
#: merges clusters nor attaches its text to them, because a whole-page
#: string is not evidence about where anything is. It is untouched on the
#: page record (`page["uocr"]`), which is where the document lane reads it.
MAX_CLUSTERS_PER_READING = 5


def _positioned(hits: tuple[int, ...]) -> tuple[int, ...]:
    return _POSITIONED[len(hits) <= MAX_CLUSTERS_PER_READING](hits)


_POSITIONED = {True: lambda hits: hits, False: lambda _hits: ()}


def _hits(box: tuple[float, ...], clusters: list[dict]) -> tuple[int, ...]:
    return tuple(
        index
        for index, cluster in enumerate(clusters)
        if _overlaps(box, cluster["bbox"])
    )


def _overlaps(a: tuple[float, ...], b: tuple[float, ...]) -> bool:
    return min(a[2], b[2]) > max(a[0], b[0]) and min(a[3], b[3]) > max(a[1], b[1])


def _link(parent: list[int], hits: tuple[int, ...]) -> None:
    _JOIN[len(hits) > 1](parent, hits)


def _join_all(parent: list[int], hits: tuple[int, ...]) -> None:
    head = hits[0]
    for index in hits[1:]:
        parent[_root(parent, index)] = _root(parent, head)


def _join_none(parent: list[int], hits: tuple[int, ...]) -> None:
    return None


_JOIN = {True: _join_all, False: _join_none}


#: A sentinel an int index can never equal, so `iter(step, _NEVER)` is an
#: unbounded LAZY stream. What ends the walk is the `takewhile` predicate that
#: consumes it, plus the `islice` bound below -- not a hand-written loop
#: condition. Same complexity as the `while` it replaces: O(path) per find,
#: one pass, still with path compression.
_NEVER = object()


def _walk(parent: list[int], index: int):
    """index, parent[index], parent[parent[index]], ... lazily.

    At the root the stream repeats the root forever; `_not_root` stops there.
    """
    state = [index]

    def step() -> int:
        node = state[0]
        state[0] = parent[node]
        return node

    return iter(step, _NEVER)


def _not_root(parent: list[int]):
    return lambda node: parent[node] != node


def _root(parent: list[int], index: int) -> int:
    """The representative of `index`, with the path compressed onto it.

    Written without `while`: union-find was the last loop in this tree, and the
    rule is that control flow is carried by total functions and reductions.

    `islice(..., len(parent) + 1)` is a real safety bound, not decoration. A
    chain in a forest of N nodes cannot exceed N links, so a parent array that
    somehow held a cycle -- which `_join_all` cannot create, but corruption
    could -- now terminates with a wrong answer instead of spinning forever. The
    grid is the bound, here too.
    """
    chain = tuple(
        takewhile(_not_root(parent), islice(_walk(parent, index), len(parent) + 1))
    )
    # Prepended, so an index that is ALREADY its own root yields itself.
    root = parent[((index,) + chain)[-1]]
    for node in chain:
        parent[node] = root
    return root


def _is_a_box(bbox) -> bool:
    """A box with no positive extent is not a box, and it is not repaired here.

    AN ENGINE RETURNED `(0.0, 413.0, 39.3, -534.8)` AND IT COST A NIGHT.
    y1 was NEGATIVE and below y0, so the region's height was -947.8. Nothing
    downstream checked: `_crop` produced a **zero-row array**, `_scale` was asked
    for `118 x -2843`, and `cv2.createCLAHE().apply()` on the empty result never
    returned. The corpus pass sat at 99.6% CPU inside that one call for NINE
    HOURS -- both GPUs idle, because the client never reached the engines --
    and finished 2 of 160 pages. One malformed rectangle.

    DROPPED, NEVER REORDERED. Sorting the corners would "fix" it into a 947-px
    tall box starting off the page, which is a number nobody measured -- and the
    trust boundary in this pipeline is that a model may propose and may direct
    attention, but may never be the source of a coordinate. A box we cannot
    believe is discarded; the ink lane still proposes that area if there is ink
    in it. Non-finite values go the same way, for the same reason.
    """
    return _BOX[isinstance(bbox, (tuple, list)) and len(bbox) == 4](bbox)


def _measured(bbox) -> bool:
    x0, y0, x1, y1 = (float(v) for v in bbox)
    finite = all(v == v and v not in (float("inf"), float("-inf")) for v in (x0, y0, x1, y1))
    return finite and x1 > x0 and y1 > y0


def _not_a_box(bbox) -> bool:
    return False


_BOX = {True: _measured, False: _not_a_box}


def _region(
    members: list[int],
    clusters: list[dict],
    attached: dict[int, list[tuple[str, dict]]],
) -> dict:
    boxes = tuple(clusters[i]["bbox"] for i in members)
    refs = tuple(clusters[i]["id"] for i in members)
    names = set()
    paddle_bbox = None
    uocr_bbox = None
    for index in members:
        names.update(_cluster_source(clusters[index]))
        for source, item in attached[index]:
            names.add(source)
            paddle_bbox = _first_box[source == "paddle" and paddle_bbox is None](
                paddle_bbox, item["bbox"]
            )
            uocr_bbox = _first_box[source == "uocr" and uocr_bbox is None](
                uocr_bbox, item["bbox"]
            )
    extent = _union(boxes)
    readings = _engine_readings(members, attached)
    return {
        # `run_ladder` and every reading it collects are keyed by this. Without
        # it the two halves of §4.2 2c did not connect at all -- `form_regions`
        # produced regions with no id and `run_ladder` raised KeyError on the
        # first one, which nothing caught because each side was tested with its
        # own hand-built fixtures. Same seam defect as ladder <-> settle.
        #
        # Derived from the region's own extent, never from `id()`: the readings
        # are argmax'd downstream, so a ref that changed between runs would make
        # the whole stage non-reproducible.
        "id": "r%05d_%05d" % (int(extent[1]), int(extent[0])),
        "cluster_refs": refs,
        "final_bbox": extent,
        "region_sources": tuple(name for name in _SOURCE_ORDER if name in names),
        "paddle_bbox": paddle_bbox,
        "uocr_bbox": uocr_bbox,
        # WHAT THE ENGINE ALREADY READ, not only where it looked.
        #
        # This record kept the BOX and dropped the TEXT, and `run_ladder`
        # then re-reads the region's crop from scratch. MEASURED on
        # `easy_drawing_1` page 1 — "printed CAD, clean" — PaddleOCR
        # returned 65 detections including 部品見積依頼書, 見積先, 品名,
        # 自動弁用ー特殊フランジ板, 材質 and 数量, and the page came out of
        # Stage 2 with ONE non-empty row: the fax header timestamp.
        #
        # The other lane measured the same loss from the cluster side:
        # of the corpus's 1,237 unread regions only 330 are single ink
        # clusters, so ~900 carry an engine box exactly like this one.
        "engine_readings": readings,
    }


def _engine_readings(
    members: list[int],
    attached: dict[int, list[tuple[str, dict]]],
) -> tuple[dict, ...]:
    """Every non-blank thing an engine read here, in READING ORDER.

    Union-find merges boxes that share an ink cluster, so one region can
    hold `SUS304`, `No1` and `t8` — which is the line the sheet prints.
    Sorted by (y, x) so the join reconstructs that line rather than the
    order the engines happened to emit."""
    rows = _distinct(
        {"source": source, "text": text, "bbox": tuple(item["bbox"])}
        for index in members
        for source, item in attached[index]
        for text in (str(item.get("text") or "").strip(),)
        if text
    )
    return _one_account(rows)


def _distinct(rows) -> tuple[dict, ...]:
    """ONE BOX, ONE READING.

    `form_regions` appends each engine box to EVERY ink cluster it overlaps,
    so a text line spanning three clusters arrives here three times. Joining
    that gave `令和 令和 令和`, `様 様` and `電機工業 ㈱ 電機工業 ㈱ 電機工業 ㈱`
    — one detection, repeated once per cluster it happened to touch.

    Keyed on (source, box, text) and first-seen order, so nothing depends on
    dict iteration or on `id()`."""
    seen: dict[tuple, dict] = {}
    for row in rows:
        seen.setdefault((row["source"], row["bbox"], row["text"]), row)
    return tuple(seen.values())


def _one_account(rows: tuple[dict, ...]) -> tuple[dict, ...]:
    """ONE engine's account of this region, not three concatenated.

    The first version kept every source, and the engines overlap: paddle
    and paddle_en read the SAME words, so joining them produced
    `御中 1#p cp 御中`, `樣 # 様` and `bero iron works be` — each line read
    twice and stitched together. Unlimited-OCR adds a third account, in
    HTML (`<table><tr><td …`).

    So the region takes the highest-priority source that read anything and
    reports what THAT engine saw. Several boxes from one engine still join,
    which is the point — `SUS304`, `No1` and `t8` are one printed line."""
    by_source = {
        name: tuple(row for row in rows if row["source"] == name)
        for name in _SOURCE_ORDER
    }
    chosen = tuple(by_source[name] for name in _SOURCE_ORDER if by_source[name])
    return _ACCOUNT[len(chosen) > 0](chosen)


def _ordered(chosen: tuple[tuple[dict, ...], ...]) -> tuple[dict, ...]:
    return tuple(sorted(
        chosen[0], key=lambda row: (round(row["bbox"][1]), round(row["bbox"][0]))
    ))


_ACCOUNT = {True: _ordered, False: lambda _chosen: ()}


def _cluster_source(cluster: dict) -> tuple[str, ...]:
    return _INK["from" not in cluster]


_INK = {True: ("ink_cluster",), False: ()}


def _keep(old, new):
    return old


def _take(old, new):
    return new


_first_box = {True: _take, False: _keep}


def _union(boxes: tuple[tuple[float, ...], ...]) -> tuple[float, float, float, float]:
    xs0 = tuple(b[0] for b in boxes)
    ys0 = tuple(b[1] for b in boxes)
    xs1 = tuple(b[2] for b in boxes)
    ys1 = tuple(b[3] for b in boxes)
    return (min(xs0), min(ys0), max(xs1), max(ys1))
