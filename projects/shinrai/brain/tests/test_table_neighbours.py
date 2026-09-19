"""Neighbour-row expansion — the cited row in its table, not orphaned.

When a table_row hit lands, /search returns surrounding sibling rows as an
additive ``table_neighbours`` sidecar. ``results`` (and therefore citations)
stay the hit set. Neighbour text is never merged into cited ``content``.
"""
from __future__ import annotations

from tests.conftest import NS, index_doc


def _row(index: int, content: str, table_id: int, row_index: int, **extra):
    return {
        "index": index,
        "content": content,
        "char_start": index * 40,
        "char_end": index * 40 + len(content),
        "page_start": 7,
        "page_end": 7,
        "section_path": "Cash Flow Statement",
        "meta": {
            "block_type": "table_row",
            "table_id": table_id,
            "row_index": row_index,
            "numbers": extra.pop("numbers", []),
        },
        **extra,
    }


CASH_ROWS = [
    _row(0, "invest: Cash from investing     12.0", 0, 0, numbers=["12.0"]),
    _row(1, "hitrow: Cash from Operations     340.1", 0, 1, numbers=["340.1"]),
    _row(2, "net: Net change in cash      348.0", 0, 2, numbers=["348.0"]),
    {
        "index": 3,
        "content": "cover: VanArsdel Ltd. IR Pack cover page",
        "char_start": 200,
        "char_end": 240,
        "page_start": 1,
        "page_end": 1,
        "meta": {"block_type": "prose", "position_ratio": 0.0},
    },
]


def _search(client, query="hitrow:", **kw):
    return client.post("/search", json={**NS, "query": query, **kw}).json()


def test_table_row_hit_returns_sibling_neighbours(client):
    index_doc(client, doc_id="rep64", chunks=CASH_ROWS, title="pack.txt")
    r = _search(client)
    assert r["results"], r
    hit = r["results"][0]
    assert "340.1" in hit["content"]
    assert "12.0" not in hit["content"]
    assert "table_neighbours" in r
    block = r["table_neighbours"][0]
    assert block["document_id"] == "rep64"
    assert block["table_id"] == 0
    texts = [row["content"] for row in block["rows"]]
    assert any("12.0" in t for t in texts)
    assert any("340.1" in t for t in texts)
    assert any("348.0" in t for t in texts)
    starred = [row for row in block["rows"] if row.get("hit")]
    assert any("340.1" in row["content"] for row in starred)
    assert 1 in block["hit_refs"]
    ops = next(row for row in starred if "340.1" in row["content"])
    assert ops["ref"] == 1


def test_neighbour_expansion_does_not_add_result_slots(client):
    index_doc(client, doc_id="rep64", chunks=CASH_ROWS)
    on = _search(client)
    off = _search(client, expand_table_neighbours=False)
    assert [h["chunk_id"] for h in on["results"]] == [h["chunk_id"] for h in off["results"]]
    assert on["results"][0]["content"] == off["results"][0]["content"]
    texts = [row["content"] for block in on["table_neighbours"] for row in block["rows"]]
    assert any("12.0" in t for t in texts)


def test_prose_hit_omits_table_neighbours(client):
    index_doc(client, doc_id="memo", chunks=[{
        "index": 0,
        "content": "hitrow: board minutes with no table",
        "char_start": 0,
        "char_end": 30,
        "meta": {"block_type": "prose"},
    }])
    r = _search(client)
    assert r["results"]
    assert "table_neighbours" not in r


def test_expand_table_neighbours_false_skips_sidecar(client):
    index_doc(client, doc_id="rep64", chunks=CASH_ROWS)
    r = _search(client, expand_table_neighbours=False)
    assert r["results"]
    assert "table_neighbours" not in r


def test_env_off_skips_sidecar(client, monkeypatch):
    monkeypatch.setenv("SHINRAI_GBRAIN_TABLE_NEIGHBOURS", "0")
    index_doc(client, doc_id="rep64", chunks=CASH_ROWS)
    r = _search(client)
    assert r["results"]
    assert "table_neighbours" not in r


def test_window_caps_wide_tables(client):
    rows = [
        _row(i, f"tag{i}: row {i} value {100 + i}", 0, i, numbers=[str(100 + i)])
        for i in range(20)
    ]
    # Distinctive tag so FakeEmbed ranks this row first.
    rows[10]["content"] = "hitrow: row 10 value 110"
    rows[10]["meta"]["numbers"] = ["110"]
    index_doc(client, doc_id="wide", chunks=rows)
    r = _search(client)
    block = r["table_neighbours"][0]
    top = next(
        h for h in r["results"]
        if isinstance(h.get("meta"), dict) and h["meta"].get("block_type") == "table_row"
    )
    center = top["meta"]["row_index"]
    indexes = [row["row_index"] for row in block["rows"]]
    assert center in indexes
    assert all(abs(i - center) <= 2 for i in indexes)
    assert len(indexes) <= 8
