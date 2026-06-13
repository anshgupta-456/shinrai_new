"""Memory v2 (M-A) — the per-(tenant×product) semantic-memory lane.

Proves: remember→recall round-trips; recall is ns-isolated in BOTH directions
(the wall is RED the instant the tenant/product key is swapped); a forgotten
fact leaves recall; identical content dedups; and a memory fact can NEVER leak
into doc-RAG /search (separate lane). The brain is OURS but fail-closed is the
house style, so bad payloads → 422.
"""
import pytest

from tests.conftest import index_doc


def remember(client, content, tenant="tenant-a", product="corporate", fact_id=None, source_ref="chat:c1"):
    fact = {"content": content, "source_ref": source_ref}
    if fact_id is not None:
        fact["fact_id"] = fact_id
    return client.post(
        "/memory/remember",
        json={"tenant_id": tenant, "product": product, "facts": [fact]},
    )


def recall(client, query, tenant="tenant-a", product="corporate", **kw):
    return client.post(
        "/memory/recall",
        json={"tenant_id": tenant, "product": product, "query": query, **kw},
    )


def mem_list(client, tenant="tenant-a", product="corporate"):
    return client.post("/memory/list", json={"tenant_id": tenant, "product": product})


def test_remember_and_recall_roundtrip(client):
    assert remember(client, "請求書の宛名はいつも経理部の田中さんにする。").status_code == 200
    assert remember(client, "会議の議事録は箇条書きで簡潔にまとめる方針。").status_code == 200
    r = recall(client, "議事録")
    assert r.status_code == 200
    contents = [f["content"] for f in r.json()["results"]]
    assert any("議事録" in c for c in contents)


def test_recall_ns_isolation_both_directions(client):
    # A corporate fact for tenant-a.
    assert remember(client, "顧客KITSUNE社の担当は佐藤。", tenant="tenant-a", product="corporate").status_code == 200
    # An education fact for the same tenant.
    assert remember(client, "採点は厳しめ、部分点は与えない。", tenant="tenant-a", product="education").status_code == 200

    # Wrong TENANT → genuinely empty (tenant-b's ns file holds zero facts).
    assert recall(client, "KITSUNE", tenant="tenant-b", product="corporate").json()["results"] == []

    # Wrong PRODUCT: each ns file holds only its OWN fact, so recall returns that
    # (there is no relevance threshold — the only candidate always surfaces, same
    # as doc /search). The isolation invariant is CONTENT ABSENCE across the wall:
    # the corp fact must NEVER appear in an edu recall, and vice versa. Swap the
    # tenant/product key on either side and these go RED.
    edu_view = recall(client, "KITSUNE", tenant="tenant-a", product="education").json()["results"]
    assert all("KITSUNE" not in f["content"] for f in edu_view)
    corp_view = recall(client, "採点", tenant="tenant-a", product="corporate").json()["results"]
    assert all("採点" not in f["content"] for f in corp_view)

    # …and each owning ns DOES surface its own fact (non-vacuous).
    own = recall(client, "KITSUNE", tenant="tenant-a", product="corporate").json()["results"]
    assert any("KITSUNE" in f["content"] for f in own)
    edu_own = recall(client, "採点", tenant="tenant-a", product="education").json()["results"]
    assert any("採点" in f["content"] for f in edu_own)


def test_forget_excludes_from_recall(client):
    assert remember(client, "新製品コードネームはHANABI。", fact_id="f-hanabi").status_code == 200
    assert any("HANABI" in f["content"] for f in recall(client, "HANABI").json()["results"])
    fr = client.post("/memory/forget", json={"tenant_id": "tenant-a", "product": "corporate", "fact_id": "f-hanabi"})
    assert fr.status_code == 200 and fr.json()["forgotten"] is True
    assert recall(client, "HANABI").json()["results"] == []
    assert mem_list(client).json()["facts"] == []
    # Forgetting an already-gone fact is a no-op, not an error.
    fr2 = client.post("/memory/forget", json={"tenant_id": "tenant-a", "product": "corporate", "fact_id": "f-hanabi"})
    assert fr2.status_code == 200 and fr2.json()["forgotten"] is False


def test_dedup_by_content(client):
    body = {"tenant_id": "tenant-a", "product": "corporate", "facts": [{"content": "予算は来期に持ち越す。"}]}
    assert client.post("/memory/remember", json=body).status_code == 200
    r2 = client.post("/memory/remember", json=body)  # identical content, no fact_id
    assert r2.status_code == 200
    assert r2.json()["facts"] == 1  # collapsed, not duplicated
    assert len(mem_list(client).json()["facts"]) == 1


def test_memory_never_pollutes_doc_search(client):
    # A doc AND a fact in the SAME ns. Doc-RAG /search must never surface the fact.
    assert index_doc(client, tenant="tenant-a", product="corporate").status_code == 200
    assert remember(client, "alpha: これは記憶レーンの秘密の事実です。").status_code == 200
    doc_hits = client.post(
        "/search", json={"tenant_id": "tenant-a", "product": "corporate", "query": "秘密の事実"}
    ).json()["results"]
    assert all("記憶レーン" not in h["content"] for h in doc_hits)
    # …but the memory lane still recalls it.
    assert any("記憶レーン" in f["content"] for f in recall(client, "秘密の事実").json()["results"])


def test_remember_rejects_bad_payload(client):
    base = {"tenant_id": "tenant-a", "product": "corporate"}
    for facts in ([], "notalist", [{"content": ""}], [{"content": 123}], [{"no": "content"}]):
        assert client.post("/memory/remember", json={**base, "facts": facts}).status_code == 422
    # oversized content
    assert client.post(
        "/memory/remember", json={**base, "facts": [{"content": "あ" * 5000}]}
    ).status_code == 422
    # bad ns rejected before facts
    assert client.post("/memory/remember", json={"product": "corporate", "facts": [{"content": "x"}]}).status_code == 422


def test_recall_and_list_reject_bad_ns(client):
    assert client.post("/memory/recall", json={"product": "corporate", "query": "x"}).status_code == 422
    assert client.post("/memory/recall", json={"tenant_id": "t", "product": "corp", "query": "x"}).status_code == 422
    assert client.post("/memory/list", json={"tenant_id": "t", "product": "bad"}).status_code == 422


def test_list_limit_allows_panel_sized_requests(client):
    """The FE panel asks for limit=100 — /memory/list must accept up to 200
    (regression: it used clamp_top_k which capped at 50 → 422 → BE 502 on live)."""
    assert remember(client, "上限テスト用の事実。").status_code == 200
    assert client.post("/memory/list", json={"tenant_id": "tenant-a", "product": "corporate", "limit": 100}).status_code == 200
    assert client.post("/memory/list", json={"tenant_id": "tenant-a", "product": "corporate", "limit": 200}).status_code == 200
    # out of range still fails closed
    assert client.post("/memory/list", json={"tenant_id": "tenant-a", "product": "corporate", "limit": 201}).status_code == 422
    assert client.post("/memory/list", json={"tenant_id": "tenant-a", "product": "corporate", "limit": 0}).status_code == 422
