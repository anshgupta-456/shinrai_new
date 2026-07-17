"""Edu⟂Corp + tenant separation — by CONSTRUCTION, then attacked.

The brain's wall is one-file-per-ns + engraving. These tests prove:
zero leakage in either direction, the `|`-join ambiguity attack fails,
and a swapped ns file fails closed.
"""
import os

import pytest

from shinrai_gbrain.nsstore import NsIntegrityError, NsStore, ns_key
from tests.conftest import index_doc


def search(client, query, tenant, product, **kw):
    return client.post(
        "/search", json={"tenant_id": tenant, "product": product, "query": query, **kw}
    )


def test_cross_tenant_zero_leak(client):
    assert index_doc(client, tenant="tenant-a", product="corporate").status_code == 200
    r = search(client, "議事録", "tenant-b", "corporate")
    assert r.status_code == 200
    assert r.json()["results"] == []


def test_cross_product_zero_leak_both_directions(client):
    assert index_doc(client, tenant="t1", product="corporate").status_code == 200
    assert (
        index_doc(
            client,
            doc_id="edu1",
            tenant="t1",
            product="education",
            chunks=[{"index": 0, "content": "gamma: 採点基準は別紙の通り。"}],
        ).status_code
        == 200
    )
    corp = search(client, "採点基準", "t1", "corporate").json()["results"]
    assert all("採点基準" not in c["content"] for c in corp)
    edu = search(client, "議事録", "t1", "education").json()["results"]
    assert all("議事録" not in c["content"] for c in edu)
    # the education ns sees its OWN data (non-vacuous)
    edu_own = search(client, "採点基準", "t1", "education").json()["results"]
    assert any("採点基準" in c["content"] for c in edu_own)


def test_join_ambiguity_attack_distinct_files():
    """tenant='a|14:corporate' must NEVER alias tenant='a' (injective key)."""
    assert ns_key("a", "corporate") != ns_key("a|14:corporate", "corporate")
    assert ns_key("a|", "corporate") != ns_key("a", "|corporate")


def test_separate_files_on_disk(client, tmp_path):
    index_doc(client, tenant="ta", product="corporate")
    index_doc(client, tenant="ta", product="education", doc_id="d2",
              chunks=[{"index": 0, "content": "edu only"}])
    base = tmp_path / "gbrain"
    files = [f for f in os.listdir(base) if f.endswith(".db")]
    assert len(files) == 2  # one file per ns — no shared store to leak through


def test_engraving_mismatch_fails_closed(tmp_path):
    base = str(tmp_path)
    s = NsStore("tenant-x", "corporate", base_dir=base)
    s.close()
    victim = os.path.join(base, f"ns-{ns_key('tenant-x', 'corporate')}.db")
    impostor = os.path.join(base, f"ns-{ns_key('tenant-y', 'corporate')}.db")
    os.rename(victim, impostor)  # simulate a swapped/restored wrong file
    with pytest.raises(NsIntegrityError):
        NsStore("tenant-y", "corporate", base_dir=base)


def test_search_rejects_bad_ns(client):
    for body in (
        {"product": "corporate", "query": "x"},
        {"tenant_id": "t", "product": "corp", "query": "x"},
        {"tenant_id": ["t"], "product": "corporate", "query": "x"},
        {"tenant_id": "t\nx", "product": "corporate", "query": "x"},
    ):
        assert client.post("/search", json=body).status_code == 422
