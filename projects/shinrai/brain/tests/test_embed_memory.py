"""Indexing a long document holds its vectors as float32, not as lists of Python floats.

GBrain runs on the laptop (the user's rule, 2026-11-08: processing on the server, data on the laptop), and Core now sends a long
document whole — up to 5,000 chunks, where it used to cut every document at 400. Each 1,024-dimension vector kept as a list of
Python floats costs ~33 KB (a float object plus a pointer per number), so 5,000 of them took ~165 MB of a laptop with about
1 GB free, for the few minutes the embedding runs. The same vector as float32 is 4 KB. embed() returns the same matrix either way.
"""
from __future__ import annotations

import tracemalloc

import numpy as np

from shinrai_gbrain.backends import EMBED_BATCH, EmbedClient
from tests.test_backends_unit import FakeResponse, install_client

DIM = 1024


def _payload(n: int) -> dict:
    # what the engine's JSON decodes to: a list of DISTINCT Python float objects per vector
    return {"data": [{"embedding": [i % 7 + 1 + j * 1e-4 for j in range(DIM)]} for i in range(n)]}


def test_each_vector_is_kept_as_float32(monkeypatch):
    install_client(monkeypatch, responses=[FakeResponse(json_data=_payload(3))])
    vecs = EmbedClient("http://e")._embed_openai(["a", "b", "c"])
    assert len(vecs) == 3
    assert all(isinstance(v, np.ndarray) and v.dtype == np.float32 and v.shape == (DIM,) for v in vecs)


def test_the_matrix_is_unchanged(monkeypatch):
    install_client(monkeypatch, responses=[FakeResponse(json_data=_payload(2))])
    mat = EmbedClient("http://e").embed(["a", "b"])
    assert mat.shape == (2, DIM) and mat.dtype == np.float32
    np.testing.assert_allclose(np.linalg.norm(mat, axis=1), [1.0, 1.0], rtol=1e-6)


def test_many_batches_hold_a_few_kilobytes_per_vector(monkeypatch):
    batches = 20
    n = EMBED_BATCH * batches
    # every batch's response is built lazily, as the engine's would be, so only what the client KEEPS stays allocated
    responses = [_LazyResponse(EMBED_BATCH) for _ in range(batches)]
    install_client(monkeypatch, responses=responses)
    tracemalloc.start()
    try:
        vecs = EmbedClient("http://e")._embed_openai([f"t{i}" for i in range(n)])
        kept, _peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert len(vecs) == n
    per_vector = kept / n
    assert per_vector < 6 * 1024, f"{per_vector:.0f} bytes kept per vector; a list of Python floats is ~33 KB"


class _LazyResponse(FakeResponse):
    def __init__(self, n: int):
        super().__init__(json_data=None)
        self._n = n

    def json(self):
        return _payload(self._n)
