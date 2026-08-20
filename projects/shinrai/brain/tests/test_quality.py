"""W2.4 — persist document quality on /index; cited content stays clean."""
from __future__ import annotations

from tests.conftest import NS


QUALITY = {
    "ocr_used": True,
    "mean_confidence": 0.41,
    "low_confidence_pages": [1],
    "tables_detected": 1,
    "tables_with_structure": 0,
    "empty_pages": [2],
    "warnings": ["ocr_used", "low_ocr_confidence", "sparse_pages"],
}


def test_index_persists_quality_cited_content_unchanged(client, tmp_path):
    body = "Cash from operations was 340.1 million USD."
    r = client.post("/index", json={
        **NS,
        "document_id": "scan1",
        "title": "scan_0042.pdf",
        "quality": QUALITY,
        "chunks": [{
            "index": 0,
            "content": body,
            "primary_content": body,
            "char_start": 0,
            "char_end": len(body),
            "page_start": 1,
            "page_end": 1,
            "meta": {"block_type": "prose", "ocr_confidence": 0.41},
        }],
    })
    assert r.status_code == 200, r.text
    search = client.post("/search", json={**NS, "query": "operations"}).json()
    assert search["results"]
    assert search["results"][0]["content"] == body
    assert "ocr_used" not in search["results"][0]["content"]

    from shinrai_gbrain.nsstore import NsStore
    store = NsStore("tenant-a", "corporate", base_dir=str(tmp_path / "gbrain"))
    try:
        got = store.document_quality("scan1")
        assert got["ocr_used"] is True
        assert got["mean_confidence"] == 0.41
        assert got["low_confidence_pages"] == [1]
        assert "ocr_used" in got["warnings"]
    finally:
        store.close()


def test_malformed_quality_is_failsoft(client):
    body = "plain chunk"
    r = client.post("/index", json={
        **NS,
        "document_id": "qbad",
        "title": "x.txt",
        "quality": "not-an-object",
        "chunks": [{
            "index": 0, "content": body,
            "char_start": 0, "char_end": len(body),
            "page_start": 1, "page_end": 1,
        }],
    })
    assert r.status_code == 200, r.text
    search = client.post("/search", json={**NS, "query": "plain"}).json()
    assert search["results"][0]["content"] == body
