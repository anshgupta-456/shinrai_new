"""§9.0 D5 — the PDF's own text layer. Exact text, exact boxes, zero recognition.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

A third SOURCE, not a third OCR engine. `from_runs` is the total function:
whatever the extractor found becomes labelled `pdftext` reads. An empty
layer is the empty set.
"""

from __future__ import annotations


def from_runs(runs: tuple[dict, ...]) -> tuple[dict, ...]:
    return tuple(_run(item) for item in runs)


def extract_runs(path, dpi: float = 200.0) -> tuple[dict, ...]:
    """Exact text + exact boxes from the PDF's own layer. Empty set if none."""
    import pypdfium2 as pdfium

    doc = pdfium.PdfDocument(str(path))
    try:
        return tuple(
            run
            for index in range(len(doc))
            for run in _page_runs(doc[index], index + 1, dpi)
        )
    finally:
        _close(doc)


def _page_runs(page, page_no: int, dpi: float) -> tuple[dict, ...]:
    scale = float(dpi) / 72.0
    height = float(page.get_height())
    textpage = page.get_textpage()
    try:
        n_chars = textpage.count_chars()
        chars = tuple(
            _char_run(textpage, index, page_no, scale, height)
            for index in range(n_chars)
        )
        return tuple(_run(item) for item in _join_runs(chars))
    finally:
        _close(textpage)


def _char_run(textpage, index: int, page_no: int, scale: float, height: float) -> dict:
    glyph = textpage.get_text_range(index=index, count=1)
    left, bottom, right, top = textpage.get_charbox(index)
    return {
        "page": page_no,
        "bbox_px": (
            left * scale,
            (height - top) * scale,
            right * scale,
            (height - bottom) * scale,
        ),
        "text": glyph,
    }


def _join_runs(chars: tuple[dict, ...]) -> tuple[dict, ...]:
    grouped: list[dict] = []
    for item in chars:
        _APPEND[_continues(grouped, item)](grouped, item)
    return tuple(grouped)


def _continues(grouped: list[dict], item: dict) -> bool:
    return bool(grouped) and grouped[-1]["page"] == item["page"] and item["text"] != ""


def _extend_run(grouped: list[dict], item: dict) -> None:
    head = grouped[-1]
    head["text"] += item["text"]
    head["bbox_px"] = _merge_box(head["bbox_px"], item["bbox_px"])


def _new_run(grouped: list[dict], item: dict) -> None:
    grouped.append(
        {
            "page": item["page"],
            "bbox_px": item["bbox_px"],
            "text": item["text"],
        }
    )


_APPEND = {True: _extend_run, False: _new_run}


def _merge_box(a, b):
    return (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))


def _close(obj) -> None:
    closer = getattr(obj, "close", None)
    _DO_CLOSE[closer is not None](obj)


def _call_close(obj) -> None:
    obj.close()


def _noop(obj) -> None:
    return None


_DO_CLOSE = {True: _call_close, False: _noop}


def _run(item: dict) -> dict:
    return {
        "engine": "pdftext",
        "page": int(item["page"]),
        "bbox_px": tuple(item["bbox_px"]),
        "text": str(item["text"]),
        "confidence": 1.0,
    }
