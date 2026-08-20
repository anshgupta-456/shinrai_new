"""Deterministic per-chunk metadata (Stage 3.1–3.3).

Numbers / dates / currencies / entities live in meta, never in cited content.
The identity-card gazetteer tags chunks that mention the issuer. No LLM.
"""
from __future__ import annotations

from shinrai_ingest.chunker import Chunk
from shinrai_ingest.chunk_meta import annotate_chunks, extract_chunk_meta
from shinrai_ingest.table_rows import expand_table_row_chunks


PROSE = (
    "Cash from operations was 340.1 million USD in FY2023 Q2 for VanArsdel Ltd.\n"
    "The ratio improved 27.0% versus the prior period."
)

JA = "株式会社北風の営業CFは340.1百万ドルであった（2023年度 第2四半期）。"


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
        meta=kw.get("meta"),
    )


def test_prose_extracts_numbers_dates_currency_and_units():
    meta = extract_chunk_meta(
        _chunk(PROSE),
        identity={"issuer": "VanArsdel Ltd.", "lang": "en"},
        chunks_total=4,
    )
    assert meta["block_type"] == "prose"
    assert "340.1" in meta["numbers"]
    assert "27.0" in meta["numbers"]
    assert "USD" in meta["currencies"]
    assert any("million" in u.lower() or "usd" in u.lower() for u in meta["units"])
    assert any("%" in u for u in meta["units"])
    assert "FY2023" in meta["dates"]
    assert "Q2" in meta["dates"]
    assert "VanArsdel Ltd." in meta["entities"]
    assert meta["lang"] == "en"
    assert meta["chunks_total"] == 4
    assert meta["position_ratio"] == 0.0
    assert meta["heading_local"] == "Cash Flow Statement"
    assert meta["source_lane"] == "deterministic"


def test_gazetteer_does_not_invent_issuer_on_unrelated_chunk():
    meta = extract_chunk_meta(
        _chunk("Inventory days were unchanged."),
        identity={"issuer": "VanArsdel Ltd."},
        chunks_total=2,
    )
    assert "entities" not in meta or "VanArsdel Ltd." not in meta.get("entities", [])


def test_japanese_numbers_and_period():
    meta = extract_chunk_meta(
        _chunk(JA),
        identity={"issuer": "株式会社北風", "lang": "ja"},
        chunks_total=1,
    )
    assert "340.1" in meta["numbers"]
    assert any("ドル" in c or "USD" in c for c in meta.get("currencies", []) + meta.get("units", []))
    assert "FY2023" in meta["dates"] or "2023年度" in meta["dates"]
    assert "Q2" in meta["dates"]
    assert "株式会社北風" in meta["entities"]
    assert meta["lang"] == "ja"


def test_content_is_never_mutated():
    ch = _chunk(PROSE)
    before = ch.content
    annotate_chunks([ch], identity={"issuer": "VanArsdel Ltd."})
    assert ch.content == before
    assert ch.primary_content == before
    assert "VanArsdel Ltd. ▸" not in ch.content


def test_table_row_keeps_row_label_and_gains_envelope():
    parent = _chunk(
        "Activity                 USD mm\n"
        "Cash from Operations     340.1\n"
        "Cash from Investing      (12.4)\n"
    )
    rows = expand_table_row_chunks([parent])
    annotate_chunks(rows, identity={"issuer": "VanArsdel Ltd."})
    ops = next(c for c in rows if "340.1" in (c.primary_content or "") and (c.meta or {}).get("block_type") == "table_row")
    assert (ops.meta or {}).get("row_label", "").startswith("Activity:")
    assert (ops.meta or {}).get("block_type") == "table_row"
    assert "340.1" in (ops.meta or {}).get("numbers", [])
    assert "USD" in (ops.meta or {}).get("currencies", [])


def test_list_and_kv_block_types():
    listed = extract_chunk_meta(_chunk("- Revenue grew\n- Costs fell"), chunks_total=1)
    kv = extract_chunk_meta(_chunk("Issuer: VanArsdel Ltd.\nPeriod: FY2023 Q2"), chunks_total=1)
    assert listed["block_type"] == "list"
    assert kv["block_type"] == "kv"


def test_position_ratio_uses_chunk_index_over_total():
    chunks = [_chunk(f"paragraph {i} with enough text.", index=i) for i in range(4)]
    annotate_chunks(chunks, identity={})
    assert chunks[0].meta["position_ratio"] == 0.0
    assert chunks[3].meta["position_ratio"] == 0.75
    assert all(c.meta["chunks_total"] == 4 for c in chunks)


def test_disable_env_leaves_prose_unannotated(monkeypatch):
    monkeypatch.setenv("SHINRAI_INGEST_CHUNK_META", "0")
    ch = _chunk(PROSE)
    annotate_chunks([ch], identity={"issuer": "VanArsdel Ltd."})
    assert ch.meta is None


def test_ingest_returns_meta_on_body_chunk():
    import asyncio

    import httpx

    from shinrai_ingest.server import build_app

    body = (
        "VanArsdel Ltd.\nInvestor Relations Pack\nFY2023 Q2\n\n"
        "Cash from operations was 340.1 million USD.\n"
    )

    async def go():
        transport = httpx.ASGITransport(app=build_app())
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
            return await c.post(
                "/ingest",
                files={"file": ("pack.txt", body.encode("utf-8"))},
                data={"tenant_id": "tenant-1", "product": "corporate"},
            )

    payload = asyncio.run(go()).json()
    hits = [
        c
        for c in payload["chunks"]
        if "340.1" in c["content"] and not c["content"].startswith("VanArsdel")
    ]
    assert hits
    meta = hits[0].get("meta") or {}
    assert "340.1" in meta.get("numbers", [])
    assert not hits[0]["content"].startswith("VanArsdel Ltd. ▸")
