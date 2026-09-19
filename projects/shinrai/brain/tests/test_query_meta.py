"""Stage 6.1 / 6.4 — query metadata extract + post-rerank score adjust.

Boost, never hard-filter. Apply after rerank and BEFORE the per-document
cap so a numeric row can outrank a cover page and keep its slot.
Cited ``content`` stays the raw chunk (TRUST).
"""
from __future__ import annotations

import hashlib
from types import SimpleNamespace

import numpy as np
import pytest
from fastapi.testclient import TestClient

import shinrai_gbrain.server as server
from shinrai_gbrain.query_meta import (
    WEIGHTS,
    apply_meta_scores,
    extract_query_meta,
    score_multiplier,
)
from shinrai_gbrain.server import build_app


class SpyEmbed:
    @property
    def configured(self) -> bool:
        return True

    def embed(self, texts):
        out = []
        for t in texts:
            seed = int.from_bytes(hashlib.sha256(t.encode()).digest()[:8], "big")
            v = np.random.default_rng(seed).standard_normal(16).astype(np.float32)
            out.append(v / np.linalg.norm(v))
        return np.vstack(out)


class PreferCoverRerank:
    """Cover page first, numeric row last, tiny score gaps so 6.4 can reorder."""

    @property
    def configured(self) -> bool:
        return True

    def rerank(self, query, documents, top_n):
        def rank_key(item):
            i, doc = item
            if "340.1" in doc:
                return (3, i)
            if "cover page" in doc:
                return (0, i)
            if "board minutes" in doc:
                return (1, i)
            return (2, i)

        ranked = sorted(enumerate(documents), key=rank_key)
        return [(i, 1.0 - rank * 0.01) for rank, (i, _) in enumerate(ranked)][:top_n]


IDENTITY = {
    "issuer": "VanArsdel Ltd.",
    "title_text": "Investor Relations Pack",
    "period": {"fy": 2023, "quarter": "Q2"},
    "lang": "en",
}

NS = {"tenant_id": "tenant-a", "product": "corporate"}
QUERY = "How much cash from operations did VanArsdel Ltd. report in FY2023 Q2?"
ROW_BODY = "Cash from Operations     340.1"
COVER_BODY = "VanArsdel Ltd. Investor Relations Pack FY2023 Q2 cover page"


def _chunk(*, identity=None, meta=None):
    return SimpleNamespace(identity=identity, meta=meta)


# ─────────────────────────── extract_query_meta ─────────────────────────────
def test_extract_en_how_much_fy_q_and_issuer():
    m = extract_query_meta(
        "How much was cash from operations for VanArsdel Ltd. in FY2023 Q2?"
    )
    assert m["wants_number"] is True
    assert "FY2023" in m["dates"]
    assert "Q2" in m["dates"]
    assert any("VanArsdel" in e for e in m["entities"])


def test_extract_ja_ikura_nendo_and_quarter():
    m = extract_query_meta("株式会社北風の2023年度第2四半期の営業CFはいくら")
    assert m["wants_number"] is True
    assert "FY2023" in m["dates"]
    assert "2023年度" in m["dates"]
    assert "Q2" in m["dates"]
    assert any("北風" in e for e in m["entities"])


def test_extract_nani_ga_is_not_wants_number():
    m = extract_query_meta("何が決まった?")
    assert m["wants_number"] is False


# ─────────────────────────── score_multiplier ───────────────────────────────
def test_numeric_row_multiplier_beats_cover_page():
    q_meta = extract_query_meta(QUERY)
    cover = _chunk(
        identity=IDENTITY,
        meta={"block_type": "prose", "position_ratio": 0.0, "chunks_total": 2},
    )
    row = _chunk(
        identity=IDENTITY,
        meta={
            "block_type": "table_row",
            "numbers": ["340.1"],
            "position_ratio": 0.5,
        },
    )
    cover_m = score_multiplier(cover, q_meta, QUERY)
    row_m = score_multiplier(row, q_meta, QUERY)
    assert cover_m == pytest.approx(
        1.0
        + WEIGHTS["entity_match_doc"]
        + WEIGHTS["period_match_doc"]
        + WEIGHTS["cover_numeric"]
    )
    assert row_m == pytest.approx(
        1.0
        + WEIGHTS["entity_match_doc"]
        + WEIGHTS["period_match_doc"]
        + WEIGHTS["wants_number_and_numbers"]
    )
    assert 1.0 * cover_m < 0.99 * row_m


def test_missing_identity_and_meta_is_noop():
    q_meta = extract_query_meta(QUERY)
    bare = _chunk(identity=None, meta=None)
    assert score_multiplier(bare, q_meta, QUERY) == pytest.approx(1.0)


def test_boilerplate_and_low_ocr_penalties():
    q_meta = extract_query_meta("what is the policy")
    row = _chunk(
        identity=None,
        meta={"block_type": "boilerplate", "ocr_confidence": 0.4},
    )
    assert score_multiplier(row, q_meta, "what is the policy") == pytest.approx(
        1.0 + WEIGHTS["boilerplate"] + WEIGHTS["low_ocr"]
    )


def test_apply_meta_scores_reorders_close_rerank():
    cover = _chunk(
        identity=IDENTITY,
        meta={"block_type": "prose", "position_ratio": 0.0},
    )
    row = _chunk(
        identity=IDENTITY,
        meta={"block_type": "table_row", "numbers": ["340.1"], "position_ratio": 0.5},
    )
    out = apply_meta_scores([(10, 1.0), (20, 0.99)], {10: cover, 20: row}, QUERY)
    assert [rid for rid, _ in out][0] == 20


def test_apply_meta_scores_disabled_is_identity(monkeypatch):
    monkeypatch.setenv("SHINRAI_GBRAIN_META_SCORE", "0")
    cover = _chunk(identity=IDENTITY, meta={"position_ratio": 0.0})
    row = _chunk(
        identity=IDENTITY,
        meta={"numbers": ["340.1"], "position_ratio": 0.5},
    )
    ordered = [(10, 1.0), (20, 0.99)]
    assert apply_meta_scores(ordered, {10: cover, 20: row}, QUERY) == ordered


# ─────────────────────────── /search e2e ────────────────────────────────────
def _index_vanarsdel(client):
    r = client.post("/index", json={
        **NS,
        "document_id": "rep64",
        "title": "pack.txt",
        "identity": IDENTITY,
        "chunks": [
            {
                "index": 0,
                "content": COVER_BODY,
                "meta": {
                    "block_type": "prose",
                    "position_ratio": 0.0,
                    "chunks_total": 4,
                },
            },
            {
                "index": 1,
                "content": "VanArsdel Ltd. FY2023 Q2 board minutes were approved.",
                "meta": {
                    "block_type": "prose",
                    "position_ratio": 0.2,
                    "chunks_total": 4,
                },
            },
            {
                "index": 2,
                "content": "VanArsdel Ltd. FY2023 Q2 outlook commentary without figures.",
                "meta": {
                    "block_type": "prose",
                    "position_ratio": 0.4,
                    "chunks_total": 4,
                },
            },
            {
                "index": 3,
                "content": ROW_BODY,
                "primary_content": ROW_BODY,
                "meta": {
                    "block_type": "table_row",
                    "numbers": ["340.1"],
                    "row_label": "Activity: Cash from Operations, USD mm: 340.1",
                    "position_ratio": 0.6,
                    "chunks_total": 4,
                },
            },
        ],
    })
    assert r.status_code == 200


def test_search_numeric_row_beats_cover_before_per_doc_cap(monkeypatch, tmp_path):
    monkeypatch.setattr(server, "IDENTITY_HEADER_ENABLED", True)
    monkeypatch.setattr(server, "PER_DOC_CAP", 3)
    client = TestClient(
        build_app(embed=SpyEmbed(), rerank=PreferCoverRerank(), data_dir=str(tmp_path / "gb"))
    )
    _index_vanarsdel(client)
    hits = client.post("/search", json={**NS, "query": QUERY, "top_k": 8}).json()["results"]
    assert hits
    assert hits[0]["content"] == ROW_BODY
    assert any(h["content"] == ROW_BODY for h in hits[:3])


def test_search_disable_env_keeps_cover_and_drops_row_via_cap(monkeypatch, tmp_path):
    monkeypatch.setenv("SHINRAI_GBRAIN_META_SCORE", "0")
    monkeypatch.setattr(server, "IDENTITY_HEADER_ENABLED", True)
    monkeypatch.setattr(server, "PER_DOC_CAP", 3)
    client = TestClient(
        build_app(embed=SpyEmbed(), rerank=PreferCoverRerank(), data_dir=str(tmp_path / "gb"))
    )
    _index_vanarsdel(client)
    hits = client.post("/search", json={**NS, "query": QUERY, "top_k": 8}).json()["results"]
    assert hits[0]["content"] == COVER_BODY
    assert all("340.1" not in h["content"] for h in hits)
