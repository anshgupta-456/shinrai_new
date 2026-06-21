"""Embedding registry API surface."""


def test_embedding_registry_endpoint_lists_default_and_eval_candidates(client, monkeypatch):
    monkeypatch.delenv("SHINRAI_EMBED_MODEL", raising=False)
    r = client.get("/embedding/registry")
    assert r.status_code == 200
    body = r.json()
    assert body["active_model"] == "BAAI/bge-m3"
    candidates = {c["model_id"]: c for c in body["candidates"]}
    assert candidates["BAAI/bge-m3"]["status"] == "default"
    assert candidates["LiquidAI/LFM2.5-Embedding-350M"]["status"] == "eval"
    assert candidates["LiquidAI/LFM2.5-Embedding-350M"]["dimension"] == 1024
    assert candidates["Qwen/Qwen3-Embedding-0.6B"]["dimension"] == 1024
    assert candidates["Qwen/Qwen3-Embedding-4B"]["dimension"] == 2560


def test_health_exposes_embedding_registry(client, monkeypatch):
    monkeypatch.delenv("SHINRAI_EMBED_MODEL", raising=False)
    body = client.get("/health").json()
    assert body["embedding_registry"]["active_model"] == "BAAI/bge-m3"
    assert any(c["model_id"] == "LiquidAI/LFM2.5-Embedding-350M" for c in body["embedding_registry"]["candidates"])
