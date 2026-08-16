/**
 * Retrieval quality services (desktop-runtime §9.3) — local / hermetic half.
 *
 * Authority: evidence verification + citation validation + sufficiency gate.
 * Full answer-accuracy lift still needs Spark verify/rerank; this module ships the
 * desktop-owned stages that must work offline and fail closed on bad citations.
 */

const STOP = new Set([
  "の",
  "は",
  "が",
  "を",
  "に",
  "で",
  "と",
  "も",
  "です",
  "ます",
  "した",
  "する",
  "ある",
  "いる",
  "か",
  "ね",
  "よ",
  "the",
  "a",
  "an",
  "is",
  "are",
  "of",
  "to",
  "in",
  "on",
  "for",
  "and",
]);

/** Tokenize for overlap — CJK bigrams over the full string + EN words; drop stop noise. */
export function qualityTokens(text) {
  if (!text) return [];
  const s = String(text).toLowerCase();
  const cjk = [...s.matchAll(/[\u3040-\u30ff\u3400-\u9fff]/g)].map((m) => m[0]).join("");
  const bigrams = [];
  for (let i = 0; i < cjk.length - 1; i += 1) {
    bigrams.push(cjk.slice(i, i + 2));
  }
  if (cjk.length === 1) bigrams.push(cjk);
  const en = s.match(/[a-z0-9]+/g) || [];
  return [...bigrams, ...en].filter((t) => t.length > 1 && !STOP.has(t));
}

function jaccard(a, b) {
  const A = new Set(a);
  const B = new Set(b);
  if (A.size === 0 || B.size === 0) return 0;
  let inter = 0;
  for (const x of A) if (B.has(x)) inter += 1;
  return inter / (A.size + B.size - inter);
}

/**
 * Sufficiency gate — decide whether fused results are strong enough to skip adaptive round 2.
 * Signals: top-score mass, dense∩BM25 head agreement, multi-doc coverage.
 */
export function sufficiencyGate(results, { denseIds = [], bm25Ids = [] } = {}) {
  const top = results.slice(0, 5);
  const scores = top.map((r) => Number(r.rrf ?? r.score ?? 0));
  const mass = scores.reduce((a, b) => a + Math.max(0, b), 0);
  const headDense = new Set(denseIds.slice(0, 5));
  const headBm = new Set(bm25Ids.slice(0, 5));
  let agree = 0;
  for (const id of headDense) if (headBm.has(id)) agree += 1;
  const docs = new Set(top.map((r) => r.doc_id).filter(Boolean));
  const strong =
    top.length >= 1 &&
    (agree >= 1 || mass > 0.02) &&
    (docs.size >= 1 || top.length >= 2);
  return {
    strong,
    mass,
    head_agreement: agree,
    doc_coverage: docs.size,
    adaptive_round2: !strong,
  };
}

/**
 * Local evidence verification — does the chunk lexically support the question?
 * Drop topical-but-non-answering chunks. If every hit would be dropped, keep the
 * original list (fail-soft) so project filters / short queries never go empty.
 * Spark/batched verify remains the production accuracy path (§9.4).
 */
export function verifyEvidence(query, results, { minOverlap = 0.12 } = {}) {
  const qTok = qualityTokens(query);
  const verified = [];
  const dropped = [];
  for (const r of results) {
    const overlap = jaccard(qTok, qualityTokens(r.content || r.primary_content || ""));
    const item = { ...r, verify_overlap: overlap, verified: overlap >= minOverlap };
    if (item.verified) verified.push(item);
    else dropped.push(item);
  }
  if (verified.length === 0 && results.length > 0) {
    return {
      verified: results.map((r) => ({ ...r, verify_overlap: 0, verified: false, kept_failsoft: true })),
      dropped: [],
      minOverlap,
      failsoft: true,
    };
  }
  return { verified, dropped, minOverlap, failsoft: false };
}

/**
 * Citation validation — every [n] (1-based) must resolve to evidence[n-1].
 * Unresolvable citations are marked unverified (TRUST fail-closed on the desktop half).
 */
export function validateCitations(answerText, evidence) {
  const refs = [...String(answerText || "").matchAll(/\[(\d+)\]/g)].map((m) => Number(m[1]));
  const issues = [];
  const resolved = [];
  for (const n of refs) {
    const idx = n - 1;
    if (!Number.isInteger(n) || n < 1 || idx >= evidence.length || !evidence[idx]) {
      issues.push({ n, reason: "UNRESOLVED" });
    } else {
      resolved.push({ n, evidence_id: evidence[idx].evidence_id || evidence[idx].id });
    }
  }
  return {
    ok: issues.length === 0,
    refs,
    resolved,
    issues,
    unverified: issues.map((i) => i.n),
  };
}

/**
 * Evidence snapshot rows — quoted text survives re-chunking (§5.3 / §9.3).
 */
export function snapshotEvidence(results, { query = "", answerId = null } = {}) {
  const at = new Date().toISOString();
  return results.map((r, i) => ({
    evidence_id: r.evidence_id || `ev-${answerId || "q"}-${i + 1}`,
    rank: i + 1,
    chunk_id: r.id || r.chunk_id,
    doc_id: r.doc_id,
    quote: String(r.content || r.primary_content || "").slice(0, 2000),
    query,
    snapshotted_at: at,
  }));
}

/**
 * End-to-end local quality pass after fusion (before Spark rerank/verify).
 */
export function applyLocalQuality(query, results, { denseIds, bm25Ids } = {}) {
  const sufficiency = sufficiencyGate(results, { denseIds, bm25Ids });
  const { verified, dropped, failsoft } = verifyEvidence(query, results);
  const snapshots = snapshotEvidence(verified, { query });
  return {
    sufficiency,
    results: verified,
    dropped,
    evidence: snapshots,
    failsoft: !!failsoft,
  };
}

/**
 * Recall@k for labeled eval — relevant id set vs ranked results.
 */
export function recallAtK(rankedIds, relevantIds, k = 5) {
  const rel = new Set(relevantIds);
  if (rel.size === 0) return { recall: 0, hits: 0, relevant: 0 };
  const head = rankedIds.slice(0, k);
  let hits = 0;
  for (const id of head) if (rel.has(id)) hits += 1;
  return { recall: hits / rel.size, hits, relevant: rel.size, k };
}

/**
 * MRR@k — reciprocal rank of the first relevant hit (0 if none in head).
 */
export function mrrAtK(rankedIds, relevantIds, k = 5) {
  const rel = new Set(relevantIds);
  if (rel.size === 0) return { mrr: 0, rank: null, k };
  const head = rankedIds.slice(0, k);
  for (let i = 0; i < head.length; i += 1) {
    if (rel.has(head[i])) return { mrr: 1 / (i + 1), rank: i + 1, k };
  }
  return { mrr: 0, rank: null, k };
}

function tokenF1(aTok, bTok) {
  const A = new Set(aTok);
  const B = new Set(bTok);
  if (A.size === 0 || B.size === 0) return 0;
  let inter = 0;
  for (const x of A) if (B.has(x)) inter += 1;
  const precision = inter / B.size;
  const recall = inter / A.size;
  if (precision + recall === 0) return 0;
  return (2 * precision * recall) / (precision + recall);
}

/**
 * Hermetic evidence↔gold support (desktop half of answer-accuracy).
 * Corporate RAG scored LLM answers F1≥0.5; here we score whether *retrieved
 * evidence quotes* cover the gold answer — no Spark/LLM required.
 * Prefer exact/near span containment for short JA answers; fall back to token F1.
 * Production answer accuracy >31.3% still needs Spark verify/rerank + synth.
 */
export function evidenceAnswerSupport(goldAnswer, evidence, { minF1 = 0.5 } = {}) {
  const gold = String(goldAnswer || "").trim().toLowerCase();
  const goldTok = qualityTokens(gold);
  if (!gold) {
    return { f1: 0, supported: false, best_rank: null, minF1, mode: "empty" };
  }
  let best = 0;
  let bestRank = null;
  let mode = "f1";
  const quotes = (evidence || []).map((e) =>
    String(e.quote || e.content || e.primary_content || "").toLowerCase(),
  );
  for (let i = 0; i < quotes.length; i += 1) {
    const q = quotes[i];
    if (!q) continue;
    // Span containment — short gold answers (e.g. 「毎月25日」「みずほ銀行」).
    if (gold.length >= 2 && q.includes(gold)) {
      return { f1: 1, supported: true, best_rank: i + 1, minF1, mode: "span" };
    }
    // Soft: all gold tokens present in quote (order-free).
    if (goldTok.length > 0) {
      const qTok = new Set(qualityTokens(q));
      const allIn = goldTok.every((t) => qTok.has(t));
      if (allIn) {
        return { f1: 1, supported: true, best_rank: i + 1, minF1, mode: "tokens_in" };
      }
    }
    const f1 = tokenF1(goldTok, qualityTokens(q));
    if (f1 > best) {
      best = f1;
      bestRank = i + 1;
      mode = "f1";
    }
  }
  const union = quotes.slice(0, 3).join(" ");
  if (gold.length >= 2 && union.includes(gold)) {
    return { f1: 1, supported: true, best_rank: bestRank || 1, minF1, mode: "span_union" };
  }
  const unionF1 = tokenF1(goldTok, qualityTokens(union));
  if (unionF1 > best) {
    best = unionF1;
    bestRank = bestRank || 1;
    mode = "f1_union";
  }
  return { f1: best, supported: best >= minF1, best_rank: bestRank, minF1, mode };
}
