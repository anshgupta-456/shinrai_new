"""Per-kind chunk sizing (Stage 5.3, opt-in).

Product default is 1000/200. Tabular-450 routing requires
SHINRAI_INGEST_CHUNK_ROUTER=1. Explicit SHINRAI_INGEST_CHUNK_MAX_CHARS wins.
"""
from __future__ import annotations

from shinrai_ingest.chunk_size import (
    PROSE_MAX,
    TABULAR_MAX,
    TRANSCRIPT_MAX,
    choose_chunk_size,
    table_char_ratio,
)
from shinrai_ingest.chunker import chunk_sections
from shinrai_ingest.types import ParsedDocument, TextSegment


def _table_block(tag: str, rows: int = 8) -> str:
    lines = ["Activity                 USD mm"]
    for i in range(rows):
        lines.append(f"{tag} item {i:<3}            {100 + i}.0")
    return "\n".join(lines)


def test_prose_stays_at_1000():
    text = (
        "This agreement shall apply to all domestic subsidiaries. "
        "The parties agree the governing law is Japan.\n\n"
    ) * 6
    max_chars, profile, ratio = choose_chunk_size(text, filename="contract.txt")
    assert profile == "prose"
    assert max_chars == PROSE_MAX == 1000
    assert ratio < 0.35


def test_default_router_off_keeps_tabular_looking_docs_at_1000():
    text = "\n\n".join(_table_block(f"T{i}") for i in range(4))
    max_chars, profile, _ = choose_chunk_size(text, filename="pack.txt")
    assert profile == "prose"
    assert max_chars == 1000


def test_space_aligned_tables_route_to_tabular_when_router_on(monkeypatch):
    monkeypatch.setenv("SHINRAI_INGEST_CHUNK_ROUTER", "1")
    text = "\n\n".join(_table_block(f"T{i}") for i in range(4))
    max_chars, profile, ratio = choose_chunk_size(text, filename="pack.txt")
    assert profile == "tabular"
    assert max_chars == TABULAR_MAX
    assert 400 <= max_chars <= 500
    assert ratio >= 0.35


def test_xlsx_filename_is_tabular_even_when_short(monkeypatch):
    monkeypatch.setenv("SHINRAI_INGEST_CHUNK_ROUTER", "1")
    max_chars, profile, _ = choose_chunk_size("a\tb\n1\t2\n", filename="book.xlsx")
    assert profile == "tabular"
    assert max_chars == TABULAR_MAX


def test_transcript_filename_is_wider(monkeypatch):
    monkeypatch.setenv("SHINRAI_INGEST_CHUNK_ROUTER", "1")
    max_chars, profile, _ = choose_chunk_size("hello speaker one " * 20, filename="call.vtt")
    assert profile == "transcript"
    assert max_chars == TRANSCRIPT_MAX == 1500


def test_explicit_env_overrides_router(monkeypatch):
    monkeypatch.setenv("SHINRAI_INGEST_CHUNK_MAX_CHARS", "800")
    text = "\n\n".join(_table_block(f"T{i}") for i in range(4))
    max_chars, profile, _ = choose_chunk_size(text, filename="pack.txt")
    assert profile == "override"
    assert max_chars == 800


def test_router_off_keeps_prose_default(monkeypatch):
    monkeypatch.setenv("SHINRAI_INGEST_CHUNK_ROUTER", "0")
    text = "\n\n".join(_table_block(f"T{i}") for i in range(4))
    max_chars, profile, _ = choose_chunk_size(text, filename="pack.txt")
    assert profile == "prose"
    assert max_chars == 1000


def test_tabular_size_splits_adjacent_tables_prose_size_merges():
    text = _table_block("A", 12) + "\n\n" + _table_block("B", 12)
    assert TABULAR_MAX < len(_table_block("A", 12)) + 2 + len(_table_block("B", 12)) < PROSE_MAX
    parsed = ParsedDocument(
        text=text,
        segments=[TextSegment(kind="text", index=0, char_start=0, char_end=len(text))],
    )
    at_prose = chunk_sections(parsed, max_chars=PROSE_MAX, overlap=0)
    at_tab = chunk_sections(parsed, max_chars=TABULAR_MAX, overlap=0)
    assert len(at_tab) > len(at_prose)


def test_tabular_size_still_does_not_split_one_table_mid_row():
    block = _table_block("Solo", 20)
    assert len(block) > TABULAR_MAX
    parsed = ParsedDocument(text=block)
    chunks = chunk_sections(parsed, max_chars=TABULAR_MAX, overlap=0)
    assert any("Solo item 0" in c.primary_content and "Solo item 19" in c.primary_content for c in chunks)


def test_ingest_default_reports_prose_1000_on_tabular_txt():
    import asyncio

    import httpx

    from shinrai_ingest.server import build_app

    body = ("\n\n".join(_table_block(f"T{i}") for i in range(4))).encode("utf-8")

    async def go():
        transport = httpx.ASGITransport(app=build_app())
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
            return await c.post(
                "/ingest",
                files={"file": ("cf.txt", body)},
                data={"tenant_id": "tenant-1", "product": "corporate"},
            )

    payload = asyncio.run(go()).json()
    meta = payload.get("parser_meta") or {}
    assert meta.get("chunk_profile") == "prose"
    assert meta.get("chunk_max_chars") == 1000


def test_ingest_reports_chunk_profile_on_tabular_txt_when_router_on(monkeypatch):
    import asyncio

    import httpx

    monkeypatch.setenv("SHINRAI_INGEST_CHUNK_ROUTER", "1")
    from shinrai_ingest.server import build_app

    body = ("\n\n".join(_table_block(f"T{i}") for i in range(4))).encode("utf-8")

    async def go():
        transport = httpx.ASGITransport(app=build_app())
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
            return await c.post(
                "/ingest",
                files={"file": ("cf.txt", body)},
                data={"tenant_id": "tenant-1", "product": "corporate"},
            )

    payload = asyncio.run(go()).json()
    meta = payload.get("parser_meta") or {}
    assert meta.get("chunk_profile") == "tabular"
    assert meta.get("chunk_max_chars") == TABULAR_MAX
    assert table_char_ratio(body.decode()) >= 0.35
