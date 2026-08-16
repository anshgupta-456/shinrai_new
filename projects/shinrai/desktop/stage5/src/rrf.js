/**
 * RRF fusion — GBrain values unchanged: k=60, dense 0.7, bm25 0.3 (§9.3).
 */
export const RRF_K = 60;
export const W_DENSE = 0.7;
export const W_BM25 = 0.3;

/**
 * @param {Array<{id: string, rank: number}>} dense ranked 0..n-1
 * @param {Array<{id: string, rank: number}>} bm25
 * @returns {Array<{id: string, score: number, denseRank?: number, bm25Rank?: number}>}
 */
export function rrfFuse(dense, bm25, { k = RRF_K, wDense = W_DENSE, wBm25 = W_BM25 } = {}) {
  const scores = new Map();
  const meta = new Map();
  for (const hit of dense) {
    const s = wDense * (1 / (k + hit.rank + 1));
    scores.set(hit.id, (scores.get(hit.id) || 0) + s);
    meta.set(hit.id, { ...(meta.get(hit.id) || {}), denseRank: hit.rank });
  }
  for (const hit of bm25) {
    const s = wBm25 * (1 / (k + hit.rank + 1));
    scores.set(hit.id, (scores.get(hit.id) || 0) + s);
    meta.set(hit.id, { ...(meta.get(hit.id) || {}), bm25Rank: hit.rank });
  }
  return [...scores.entries()]
    .map(([id, score]) => ({ id, score, ...meta.get(id) }))
    .sort((a, b) => b.score - a.score);
}
