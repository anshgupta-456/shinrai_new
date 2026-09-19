"""Row-level chunks for detected tables (Stage 5.2).

Keeps the parent table chunk (aggregate questions) and emits one child per
data row. Cited ``content`` is the raw row; column headers live in
``meta.row_label`` for retrieval_text only. Char spans point at the row in
the parent primary text — no new geometry (TRUST).
"""
from __future__ import annotations

import os
import re

from shinrai_ingest.chunker import Chunk, _looks_like_table

MAX_ROWS_PER_TABLE = 80
_CELL_DASH = re.compile(r"^:?-{2,}:?$")
_LINE_SEP = re.compile(r"^[\s|:\-]+$")
_NUM = re.compile(r"\(?[-+]?\d{1,3}(?:,\d{3})*(?:\.\d+)?\)?")


def expand_table_row_chunks(
    chunks: list[Chunk],
    max_rows: int = MAX_ROWS_PER_TABLE,
) -> list[Chunk]:
    """Insert labelled row chunks after each table parent. Reindexes 0..n-1."""
    if os.environ.get("SHINRAI_INGEST_TABLE_ROWS", "1") == "0":
        return chunks
    out: list[Chunk] = []
    table_id = 0
    for ch in chunks:
        body = ch.primary_content or ch.content
        children = _row_children(ch, body, table_id, max_rows)
        if not children:
            out.append(ch)
            continue
        parent = ch
        parent.meta = {**(parent.meta or {}), "block_type": "table", "table_id": table_id}
        out.append(parent)
        out.extend(children)
        table_id += 1
    for i, c in enumerate(out):
        c.index = i
    return out


def _row_children(parent: Chunk, body: str, table_id: int, max_rows: int) -> list[Chunk]:
    if not _looks_like_table(body):
        return []
    lines = [ln for ln in body.splitlines() if ln.strip()]
    parsed = [_parse_cells(ln) for ln in lines]
    first = next((i for i, cells in enumerate(parsed) if len(cells) >= 2 and not _is_sep(lines[i], cells)), None)
    if first is None:
        return []
    header_cells = parsed[first]
    data_i = first + 1
    while data_i < len(lines) and _is_sep(lines[data_i], parsed[data_i]):
        data_i += 1
    data = [
        (i, lines[i], parsed[i])
        for i in range(data_i, len(lines))
        if parsed[i] and not _is_sep(lines[i], parsed[i])
    ]
    if not data:
        return []
    use_header = _is_header_row(header_cells, [cells for _, _, cells in data])
    if not use_header:
        data = [(first, lines[first], header_cells)] + data
        header_cells = []
    children: list[Chunk] = []
    for emitted, (_, line, cells) in enumerate(data):
        if emitted >= max_rows:
            break
        if len(cells) < 2 and not header_cells:
            continue
        label = _row_label(header_cells, cells) if header_cells else ""
        start, end = _locate(parent, line)
        heading = ""
        if parent.section_path:
            heading = parent.section_path.split(" › ")[-1].strip()
        meta: dict = {
            "block_type": "table_row",
            "table_id": table_id,
            "row_index": emitted,
            "numbers": _numbers(line),
        }
        if label:
            meta["row_label"] = label
        if heading:
            meta["heading_local"] = heading[:200]
        children.append(
            Chunk(
                index=0,
                content=line,
                char_start=start,
                char_end=end,
                primary_content=line,
                page_start=parent.page_start,
                page_end=parent.page_end,
                section_id=parent.section_id,
                section_path=parent.section_path,
                meta=meta,
            )
        )
    return children


def _is_sep(line: str, cells: list[str]) -> bool:
    stripped = line.strip()
    if _LINE_SEP.match(stripped) and "-" in stripped:
        return True
    return bool(cells) and all(_CELL_DASH.match(c.strip()) for c in cells)


def _parse_cells(line: str) -> list[str]:
    raw = line.rstrip("\n")
    if "\t" in raw:
        return [c.strip() for c in raw.split("\t") if c.strip()]
    if raw.count("|") >= 2:
        parts = [c.strip() for c in raw.strip().strip("|").split("|")]
        return [c for c in parts if c]
    return [c.strip() for c in re.split(r" {2,}", raw.strip()) if c.strip()]


def _is_header_row(cells: list[str], body_rows: list[list[str]]) -> bool:
    def n_num(cs: list[str]) -> int:
        return sum(1 for c in cs if _NUM.search(c))

    if n_num(cells) == 0:
        return True
    body_nums = [n_num(r) for r in body_rows]
    return bool(body_nums) and n_num(cells) < min(body_nums)


def _row_label(headers: list[str], cells: list[str]) -> str:
    pairs = []
    for h, c in zip(headers, cells):
        hs, cs = h.strip(), c.strip()
        if hs and cs:
            pairs.append(f"{hs}: {cs}")
    return ", ".join(pairs)[:500]


def _numbers(line: str) -> list[str]:
    seen: list[str] = []
    for m in _NUM.findall(line):
        if m not in seen:
            seen.append(m)
    return seen[:32]


def _locate(parent: Chunk, line: str) -> tuple[int, int]:
    hay = parent.primary_content or parent.content
    idx = hay.find(line)
    if idx < 0:
        return parent.char_start, parent.char_end
    return parent.char_start + idx, parent.char_start + idx + len(line)
