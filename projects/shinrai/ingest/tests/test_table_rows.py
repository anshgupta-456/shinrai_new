"""Table-row chunks with header replication (Stage 5.2).

A financial table kept whole is good for never-split-mid-row, but retrieval
then has to pick one 1000-char blob. Emit one chunk per data row that carries
the column headers in meta.row_label (retrieval signal) while cited content
stays the raw row. Parent table chunk is kept. No new geometry.
"""
from __future__ import annotations

from shinrai_ingest.chunker import Chunk
from shinrai_ingest.table_rows import expand_table_row_chunks


SPACE_TABLE = (
    "CASH FLOW STATEMENT\n\n"
    "Activity                 USD mm\n"
    "Cash from Operations     340.1\n"
    "Cash from Investing      (12.4)\n"
)


def _chunk(text: str, **kw) -> Chunk:
    return Chunk(
        index=kw.get("index", 0),
        content=text,
        char_start=kw.get("char_start", 0),
        char_end=kw.get("char_end", len(text)),
        primary_content=kw.get("primary_content", text),
        page_start=kw.get("page_start", 7),
        page_end=kw.get("page_end", 7),
        section_id=kw.get("section_id", "s1"),
        section_path=kw.get("section_path", "Cash Flow Statement"),
    )


def test_space_aligned_table_emits_parent_plus_labelled_rows():
    parent = _chunk(SPACE_TABLE.strip())
    out = expand_table_row_chunks([parent])
    rows = [c for c in out if (c.meta or {}).get("block_type") == "table_row"]
    assert any((c.meta or {}).get("block_type") == "table" for c in out)
    assert len(rows) == 2
    ops = next(c for c in rows if "340.1" in c.primary_content)
    assert ops.content == ops.primary_content
    assert "USD mm" not in ops.content
    assert "USD mm: 340.1" in (ops.meta or {}).get("row_label", "")
    assert "Activity: Cash from Operations" in (ops.meta or {}).get("row_label", "")
    assert ops.section_path == "Cash Flow Statement"
    assert SPACE_TABLE.strip()[ops.char_start : ops.char_end] == ops.primary_content
    assert "340.1" in (ops.meta or {}).get("numbers", [])


def test_pipe_and_tab_tables_split_cells():
    md = _chunk("| Activity | USD mm |\n| --- | --- |\n| Cash from Operations | 340.1 |")
    tab = _chunk("項目\t金額\n営業CF\t340.1")
    md_rows = [c for c in expand_table_row_chunks([md]) if (c.meta or {}).get("block_type") == "table_row"]
    tab_rows = [c for c in expand_table_row_chunks([tab]) if (c.meta or {}).get("block_type") == "table_row"]
    assert md_rows and "Activity: Cash from Operations" in (md_rows[0].meta or {}).get("row_label", "")
    assert tab_rows and "項目: 営業CF" in (tab_rows[0].meta or {}).get("row_label", "")


def test_prose_is_not_expanded():
    prose = _chunk("The company reported consolidated revenue of 340.1 million USD in the quarter.\nThat figure excludes one-off items.")
    out = expand_table_row_chunks([prose])
    assert out == [prose]
    assert prose.meta is None


def test_parent_table_chunk_is_kept():
    parent = _chunk(SPACE_TABLE.strip())
    out = expand_table_row_chunks([parent])
    assert out[0].primary_content == parent.primary_content
    assert (out[0].meta or {}).get("block_type") == "table"
    assert any("340.1" in c.primary_content and c is not out[0] for c in out)


def test_ingest_plain_text_table_returns_row_chunks():
    import asyncio

    import httpx

    from shinrai_ingest.server import build_app

    async def go():
        transport = httpx.ASGITransport(app=build_app())
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
            return await c.post(
                "/ingest",
                files={"file": ("cf.txt", SPACE_TABLE.encode("utf-8"))},
                data={"tenant_id": "tenant-1", "product": "corporate"},
            )

    body = asyncio.run(go()).json()
    rows = [c for c in body["chunks"] if (c.get("meta") or {}).get("block_type") == "table_row"]
    assert rows
    assert all(not c["content"].startswith("Activity:") for c in rows)
    assert any("USD mm: 340.1" in (c.get("meta") or {}).get("row_label", "") for c in rows)
