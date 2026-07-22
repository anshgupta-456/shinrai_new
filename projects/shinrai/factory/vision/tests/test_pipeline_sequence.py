import asyncio
from pathlib import Path

import factory_pipeline


def test_placeholder_page_is_not_counted_as_read():
    read, unread = factory_pipeline._document_read_pages(
        "page one\n<PAGE>\n[page 2: vision fusion unavailable]", 2
    )
    assert read == [1]
    assert unread == [2]


def test_ingest_fallback_requires_explicit_page_provenance():
    complete = {
        "chunks": [
            {"content": "cover", "page_start": 1, "page_end": 1},
            {"content": "drawing", "page_start": 2, "page_end": 2},
        ]
    }
    read, unread = factory_pipeline._ingest_read_pages(complete, 2)
    assert read == [1, 2]
    assert unread == []

    read, unread = factory_pipeline._ingest_read_pages(
        {"chunks": [{"content": "unproven combined text"}]}, 2
    )
    assert read == []
    assert unread == [1, 2]


def test_partial_document_stops_before_task_planning(tmp_path, monkeypatch):
    async def run_pipeline():
        page_one = tmp_path / "page-1.png"
        page_two = tmp_path / "page-2.png"
        page_one.write_bytes(b"page-one")
        page_two.write_bytes(b"page-two")

        async def ingest(*args, **kwargs):
            return {"chunks": [{"content": "cover page"}], "regions": []}

        async def document_lane(*args, **kwargs):
            return "<PAGE>\ncover page", "unlimited-ocr"

        async def fail_if_planned(*args, **kwargs):
            raise AssertionError("task planning must wait for all pages")

        monkeypatch.setattr(factory_pipeline, "ingest_sketch", ingest)
        monkeypatch.setattr(factory_pipeline, "hybrid_doc_markdown", document_lane)
        monkeypatch.setattr(factory_pipeline, "plan_factory_extraction", fail_if_planned)

        return await factory_pipeline.run_factory_fugu_pipeline(
            page_one,
            tenant_id="test-tenant",
            product="factory",
            vision_images=[page_one, page_two],
        )

    result = asyncio.run(run_pipeline())
    assert result.ir is not None
    assert "source_pages_unread" in {item.code for item in result.ir.clarify}
    assert result.ir.metadata["source_pages"]["expected_pages"] == 2
    assert result.ir.metadata["source_pages"]["complete"] is False
