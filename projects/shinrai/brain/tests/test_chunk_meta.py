"""Stage 3 chunk meta (dates / entities / currencies) persists and is returned."""
from __future__ import annotations

import hashlib

import numpy as np
from fastapi.testclient import TestClient

import shinrai_gbrain.server as server
from shinrai_gbrain.server import _optional_meta, build_app


class SpyEmbed:
    def __init__(self):
        self.seen: list[str] = []

    @property
    def configured(self) -> bool:
        return True

    def embed(self, texts):
        self.seen.extend(texts)
        out = []
        for t in texts:
            seed = int.from_bytes(hashlib.sha256(t.encode()).digest()[:8], "big")
            v = np.random.default_rng(seed).standard_normal(16).astype(np.float32)
            out.append(v / np.linalg.norm(v))
        return np.vstack(out)


class NullRerank:
    @property
    def configured(self) -> bool:
        return True

    def rerank(self, query, documents, top_n):
        return None


def test_optional_meta_keeps_envelope_and_drops_unknown():
    kept = _optional_meta({
        "block_type": "prose",
        "numbers": ["340.1"],
        "dates": ["FY2023", "Q2"],
        "currencies": ["USD"],
        "units": ["million USD", "%"],
        "entities": ["VanArsdel Ltd."],
        "lang": "en",
        "position_ratio": 0.25,
        "chunks_total": 8,
        "heading_local": "Cash Flow",
        "source_lane": "deterministic",
        "char_density": 812,
        "secret": "drop-me",
    })
    assert kept is not None
    assert kept["block_type"] == "prose"
    assert kept["numbers"] == ["340.1"]
    assert kept["dates"] == ["FY2023", "Q2"]
    assert kept["entities"] == ["VanArsdel Ltd."]
    assert kept["currencies"] == ["USD"]
    assert "secret" not in kept
    assert kept["position_ratio"] == 0.25


def test_search_returns_stage3_meta(monkeypatch, tmp_path):
    monkeypatch.setattr(server, "IDENTITY_HEADER_ENABLED", True)
    client = TestClient(build_app(embed=SpyEmbed(), rerank=NullRerank(), data_dir=str(tmp_path / "gb")))
    body = "Cash from operations was 340.1 million USD."
    r = client.post("/index", json={
        "tenant_id": "tenant-a", "product": "corporate",
        "document_id": "rep64", "title": "pack.txt",
        "identity": {"issuer": "VanArsdel Ltd.", "lang": "en"},
        "chunks": [{
            "index": 0, "content": body, "primary_content": body,
            "meta": {
                "block_type": "prose",
                "numbers": ["340.1"],
                "dates": ["FY2023"],
                "currencies": ["USD"],
                "entities": ["VanArsdel Ltd."],
                "lang": "en",
                "position_ratio": 0.0,
                "chunks_total": 1,
            },
        }],
    })
    assert r.status_code == 200
    hits = client.post("/search", json={
        "tenant_id": "tenant-a", "product": "corporate", "query": "operations",
    }).json()["results"]
    assert hits
    meta = hits[0]["meta"]
    assert meta["numbers"] == ["340.1"]
    assert meta["dates"] == ["FY2023"]
    assert meta["entities"] == ["VanArsdel Ltd."]
    assert hits[0]["content"] == body
