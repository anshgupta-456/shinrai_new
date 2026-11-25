"""Dense search reads the vectors in batches, so a big index never sits in memory all at once.

Measured 2026-11-08 on the operator's laptop: the mailbox namespace holds 17,722 vectors (1024 x float32), and every search read
them all (fetchall, then one matrix) — ~145 MB per search, more when searches overlap, and Python keeps the high-water mark:
GBrain sat at 611 MB on a 7.5 GB laptop with 1 GB free. The ranking is unchanged: the best `limit` rows by dot product, ties
broken by the order the store returns them in, exactly as a full sort would.
"""
from __future__ import annotations

import numpy as np
import pytest

from shinrai_gbrain import nsstore
from shinrai_gbrain.nsstore import NsStore, top_k_by_dot

DIM = 16


def _rows(n: int, seed: int = 7, ties: bool = False) -> list[tuple[int, bytes]]:
    rng = np.random.default_rng(seed)
    out = []
    for i in range(n):
        v = rng.standard_normal(DIM).astype(np.float32)
        if ties and i % 3 == 0:
            v = np.ones(DIM, dtype=np.float32)  # many rows with the same score
        out.append((1000 + i, (v / np.linalg.norm(v)).astype(np.float32).tobytes()))
    return out


def _reference(rows: list[tuple[int, bytes]], q: np.ndarray, limit: int) -> list[tuple[int, float]]:
    sims = [(rid, float(np.frombuffer(b, dtype=np.float32) @ q)) for rid, b in rows]
    order = sorted(range(len(sims)), key=lambda i: (-sims[i][1], i))  # best first, ties in store order
    return [sims[i] for i in order[:limit]]


class _Cursor:
    def __init__(self, rows):
        self.rows, self.sizes = list(rows), []

    def fetchmany(self, n):
        self.sizes.append(n)
        out, self.rows = self.rows[:n], self.rows[n:]
        return out

    def fetchall(self):  # pragma: no cover - the point is that it is never called
        raise AssertionError("fetchall would hold every vector at once")


@pytest.mark.parametrize("n, limit, batch", [(0, 5, 4), (5, 0, 4), (5, 10, 4), (100, 7, 1), (100, 7, 7), (100, 40, 9), (250, 50, 2048)])
@pytest.mark.parametrize("ties", [False, True])
def test_same_ranking_as_a_full_sort(n, limit, batch, ties):
    rows = _rows(n, ties=ties)
    q = np.ones(DIM, dtype=np.float32) / np.sqrt(DIM)
    cur = _Cursor(rows)
    got = top_k_by_dot(lambda: cur.fetchmany(batch), q, limit)
    want = _reference(rows, q, limit)
    assert [r for r, _ in got] == [r for r, _ in want]
    assert np.allclose([s for _, s in got], [s for _, s in want], atol=1e-6)


def test_reads_in_batches_never_all_at_once():
    rows = _rows(50)
    cur = _Cursor(rows)
    top_k_by_dot(lambda: cur.fetchmany(8), np.ones(DIM, dtype=np.float32), 3)
    assert cur.sizes and set(cur.sizes) == {8}
    assert len(cur.sizes) == 50 // 8 + 2  # every batch, then the empty one that ends it


class _SpyConn:
    """The store's connection, except that a vector query's cursor refuses fetchall and records its batch sizes."""

    def __init__(self, conn, seen):
        self._conn, self._seen = conn, seen

    def execute(self, sql, params=()):
        cur = self._conn.execute(sql, params)
        if not sql.lstrip().upper().startswith("SELECT ID, EMB"):
            return cur
        seen = self._seen

        class _Spy:
            def fetchmany(self, n):
                seen.append(n)
                return cur.fetchmany(n)

            def fetchall(self):
                raise AssertionError("fetchall would hold every vector at once")

        return _Spy()

    def __getattr__(self, name):
        return getattr(self._conn, name)


def test_the_store_searches_in_batches(tmp_path, monkeypatch):
    """dense_top and mem_dense_top both go through the batched reader."""
    monkeypatch.setattr(nsstore, "DENSE_BATCH_ROWS", 3)
    store = NsStore("tenant-a", "corporate", base_dir=str(tmp_path))
    real = store._conn
    seen: list[int] = []
    store._conn = _SpyConn(real, seen)
    try:
        assert store.dense_top(np.ones(1024, dtype=np.float32), 5) == []
        assert store.mem_dense_top(np.ones(1024, dtype=np.float32), 5) == []
        assert seen == [3, 3]  # one (empty) batch each, of the configured size
    finally:
        store._conn = real
        store.close()
