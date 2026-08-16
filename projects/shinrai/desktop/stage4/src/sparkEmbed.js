/**
 * Server embed client — Spark alias `embed` via POST /v1/embed.
 * Desktop stores returned float32 vectors; Spark persists nothing.
 */
import crypto from "node:crypto";

const SPARK_URL_ENV = "SHINRAI_SPARK_URL";
const SPARK_EMBED_MODEL_ENV = "SHINRAI_SPARK_EMBED_MODEL";
export const SPARK_EMBED_DIM = 1024;

function l2normalize(vec) {
  let s = 0;
  for (let i = 0; i < vec.length; i += 1) s += vec[i] * vec[i];
  const n = Math.sqrt(s) || 1;
  for (let i = 0; i < vec.length; i += 1) vec[i] /= n;
  return vec;
}

/**
 * Deterministic hermetic stub vectors (dim=1024) — not lexical hashEmbed(64).
 * Marked embed_stub so gates can distinguish from live Spark.
 */
export function embedStub(texts, { dim = SPARK_EMBED_DIM } = {}) {
  return texts.map((text) => {
    const out = new Float32Array(dim);
    const tokens = String(text || " ")
      .match(/[\u3040-\u30ff\u3400-\u9fff]+|[A-Za-z0-9]+/g) || [" "];
    const scale = 1 / Math.sqrt(Math.max(1, tokens.length));
    for (const t of tokens) {
      const h = crypto.createHash("sha256").update(t, "utf8").digest();
      for (let i = 0; i < dim; i += 1) {
        out[i] += ((h[i % h.length] / 127.5) - 1) * scale;
      }
    }
    return l2normalize(out);
  });
}

/**
 * Live Spark embed — one text per POST /v1/embed (Phase 3 ABI).
 * @param {string[]} texts
 * @param {{ baseUrl?: string, model?: string, fetchImpl?: typeof fetch }} [opts]
 * @returns {Promise<Float32Array[]>}
 */
export async function embedViaSpark(texts, opts = {}) {
  const base = (opts.baseUrl || process.env[SPARK_URL_ENV] || "").replace(/\/$/, "");
  if (!base) {
    return embedStub(texts);
  }
  const fetchImpl = opts.fetchImpl || globalThis.fetch;
  if (!fetchImpl) throw new Error("fetch unavailable for Spark embed");
  const model =
    (opts.model || process.env[SPARK_EMBED_MODEL_ENV] || "").trim() || "embed";
  const out = [];
  for (const raw of texts) {
    const input = String(raw || " ").slice(0, 6000);
    const res = await fetchImpl(`${base}/v1/embed`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify({
        model,
        input,
        workload_class: "interactive",
      }),
    });
    if (!res.ok) {
      const text = await res.text().catch(() => "");
      throw new Error(`spark_embed_http_${res.status}:${text.slice(0, 200)}`);
    }
    const body = await res.json();
    const emb = body?.embeddings?.[0];
    if (!Array.isArray(emb) || !emb.length) {
      throw new Error("spark_embed_empty_vector");
    }
    out.push(l2normalize(Float32Array.from(emb)));
  }
  return out;
}

/**
 * Resolve embed path: live Spark URL → /v1/embed; else hermetic stub.
 */
export async function sparkEmbed(texts, opts = {}) {
  const base = (opts.baseUrl || process.env[SPARK_URL_ENV] || "").trim();
  if (!base || opts.forceStub) {
    const vecs = embedStub(texts, { dim: opts.dim || SPARK_EMBED_DIM });
    return { vectors: vecs, stub: true, backend: "embed_stub", dim: vecs[0]?.length || SPARK_EMBED_DIM };
  }
  const vectors = await embedViaSpark(texts, opts);
  return {
    vectors,
    stub: false,
    backend: "spark-embed",
    dim: vectors[0]?.length || SPARK_EMBED_DIM,
  };
}

/**
 * Optional Spark rerank — passages stay payload-only.
 */
export async function sparkRerank(query, passages, opts = {}) {
  const base = (opts.baseUrl || process.env[SPARK_URL_ENV] || "").replace(/\/$/, "");
  if (!base || opts.forceStub) {
    return {
      results: passages.map((_, i) => ({ index: i, score: 1 / (i + 1) })),
      stub: true,
      backend: "rerank_stub",
    };
  }
  const fetchImpl = opts.fetchImpl || globalThis.fetch;
  const model = (opts.model || "rerank").trim();
  const res = await fetchImpl(`${base}/v1/rerank`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "application/json" },
    body: JSON.stringify({
      model,
      query,
      passages,
      workload_class: "interactive",
    }),
  });
  if (!res.ok) {
    const text = await res.text().catch(() => "");
    throw new Error(`spark_rerank_http_${res.status}:${text.slice(0, 200)}`);
  }
  const body = await res.json();
  return { results: body.results || [], stub: false, backend: "spark-rerank" };
}

export { SPARK_URL_ENV, SPARK_EMBED_MODEL_ENV };
