"""The best-matching document, whole, when it is short (2026-11-06).

Grounding sent the model at most three excerpts of a document, chosen by how well each matched the question. An
e-mail is short and its answer is often in a passage that does not resemble the question: the forwarded header that
says who wrote it, the line after the greeting. On EnronQA the answer was in the right e-mail but not among the
excerpts in 6 of 46 wrong answers even after duplicate suppression was fixed. A short document is now available
whole, in reading order, with every chunk still its own citable row. Opt-in per request (``whole_document_chars``):
a request without it is answered exactly as before.
"""
from __future__ import annotations

from tests.conftest import NS


def _mail(client, doc_id="mail", body_extra=""):
    """Four chunks: the shape of a short e-mail. Content carries the chunker's overlap prefix; spans cover own text."""
    chunks = [
        {"index": 0, "content": "alpha: From: Frank Hayden Sent: Monday 1:12 PM", "char_start": 0, "char_end": 46},
        {"index": 1, "content": "1:12 PM\n\nbeta: the prize will be $66 this week", "char_start": 48, "char_end": 85,
         "primary_content": "beta: the prize will be $66 this week"},
        {"index": 2, "content": "gamma: four people still alive for the money" + body_extra, "char_start": 87,
         "char_end": 131 + len(body_extra)},
        {"index": 3, "content": "delta: Thanks, Andy", "char_start": 133 + len(body_extra),
         "char_end": 152 + len(body_extra)},
    ]
    return client.post("/index", json={**NS, "document_id": doc_id, "title": "FW: pool", "source_kind": "txt",
                                       "chunks": chunks})


def _other(client):
    chunks = [{"index": 0, "content": "beta: a different mailbox talks about the prize too", "char_start": 0,
               "char_end": 51}]
    return client.post("/index", json={**NS, "document_id": "other", "title": "other", "source_kind": "txt",
                                       "chunks": chunks})


def _search(client, query, **kw):
    r = client.post("/search", json={**NS, "query": query, **kw})
    assert r.status_code == 200, r.text
    return r.json()


def test_short_top_document_comes_back_whole_in_reading_order(client):
    _mail(client)
    _other(client)
    r = _search(client, "gamma: who is still alive", top_k=2, whole_document_chars=4000)
    assert r["results"][0]["document_id"] == "mail"
    whole = r["whole_document"]
    assert whole["document_id"] == "mail"
    assert [c["chunk_index"] for c in whole["chunks"]] == [0, 1, 2, 3]
    assert whole["chars"] > 0


def test_it_is_the_top_ranked_document_that_comes_back_whole(client):
    _mail(client)
    _other(client)
    r = _search(client, "beta: prize amount", top_k=2, whole_document_chars=4000)
    assert r["whole_document"]["document_id"] == r["results"][0]["document_id"]


def test_whole_document_rows_are_citable_like_results(client):
    _mail(client)
    r = _search(client, "beta: prize amount", whole_document_chars=4000)
    row = r["whole_document"]["chunks"][1]
    for key in ("chunk_id", "document_id", "title", "chunk_index", "content", "char_start", "char_end",
                "page_start", "page_end", "evidence_type", "primary_content", "source_kind", "meta"):
        assert key in row, key
    assert row["chunk_id"] == "mail:chunk:1"
    assert row["primary_content"] == "beta: the prize will be $66 this week"


def test_length_is_the_text_shown_not_the_overlap(client):
    """The budget counts each chunk's own text (what the model reads), not the overlap it repeats."""
    _mail(client)
    r = _search(client, "beta: prize amount", whole_document_chars=4000)
    own = [c["primary_content"] or c["content"] for c in r["whole_document"]["chunks"]]
    assert r["whole_document"]["chars"] == sum(len(t) for t in own)


def test_long_top_document_is_not_returned_whole(client):
    _mail(client, body_extra=" more words" * 60)
    r = _search(client, "beta: prize amount", whole_document_chars=200)
    assert "whole_document" not in r
    assert r["results"], "ranked results are unaffected"


def test_no_whole_document_unless_asked(client):
    _mail(client)
    plain = _search(client, "beta: prize amount")
    zero = _search(client, "beta: prize amount", whole_document_chars=0)
    assert "whole_document" not in plain
    assert "whole_document" not in zero
    assert plain["results"] == zero["results"]


def test_table_row_projections_are_left_out(client):
    """A table's row chunks repeat the table chunk's text: the whole document shows the table once."""
    chunks = [
        {"index": 0, "content": "beta: price list follows", "char_start": 0, "char_end": 24},
        {"index": 1, "content": "June MB + 11.25\nJuly MB + 11.00", "char_start": 26, "char_end": 57,
         "meta": {"block_type": "table"}},
        {"index": 2, "content": "June MB + 11.25", "char_start": 26, "char_end": 41,
         "meta": {"block_type": "table_row"}},
        {"index": 3, "content": "July MB + 11.00", "char_start": 42, "char_end": 57,
         "meta": {"block_type": "table_row"}},
    ]
    client.post("/index", json={**NS, "document_id": "prices", "title": "prices", "source_kind": "txt",
                                "chunks": chunks})
    r = _search(client, "beta: price list", whole_document_chars=4000)
    assert [c["chunk_index"] for c in r["whole_document"]["chunks"]] == [0, 1]


def test_no_results_means_no_whole_document(client):
    r = _search(client, "beta: nothing indexed", whole_document_chars=4000)
    assert r["results"] == []
    assert "whole_document" not in r


def test_bad_whole_document_chars_is_refused(client):
    _mail(client)
    for bad in ("4000", True, -1, 1.5):
        r = client.post("/search", json={**NS, "query": "beta: prize", "whole_document_chars": bad})
        assert r.status_code == 422, bad


def test_whole_document_stays_in_its_namespace(client):
    _mail(client)
    r = client.post("/search", json={"tenant_id": "tenant-b", "product": "corporate", "query": "beta: prize",
                                     "whole_document_chars": 4000}).json()
    assert r["results"] == [] and "whole_document" not in r


def test_a_document_of_too_many_parts_is_not_returned_whole(client):
    """Grounding numbers each part [1]–[k] and adds up to eight ranked excerpts after it; citation parsing (BE
    citationLadder, FE citedRefs) takes refs 1..99. A short document cut into very many chunks stays ranked."""
    from shinrai_gbrain.server import MAX_WHOLE_DOCUMENT_CHUNKS

    n = MAX_WHOLE_DOCUMENT_CHUNKS + 1
    chunks = [{"index": i, "content": f"beta: line {i}", "char_start": i * 20, "char_end": i * 20 + 10} for i in range(n)]
    client.post("/index", json={**NS, "document_id": "many", "title": "many", "source_kind": "txt", "chunks": chunks})
    r = _search(client, "beta: line", whole_document_chars=100000)
    assert "whole_document" not in r
    assert MAX_WHOLE_DOCUMENT_CHUNKS + 8 < 100
