/**
 * localFirst/embed.ts — Spark alias `embed` via POST /v1/embed → float32[1024].
 */
import crypto from "node:crypto";

export const SPARK_EMBED_DIM = 1024;
export const SPARK_URL_ENV = "SHINRAI_SPARK_URL";
export const SPARK_EMBED_MODEL_ENV = "SHINRAI_SPARK_EMBED_MODEL";

function l2normalize(vec: Float32Array): Float32Array {
    let s = 0;
    for (let i = 0; i < vec.length; i += 1) s += vec[i] * vec[i];
    const n = Math.sqrt(s) || 1;
    for (let i = 0; i < vec.length; i += 1) vec[i] /= n;
    return vec;
}

export function embedStub(texts: string[], dim = SPARK_EMBED_DIM): Float32Array[] {
    return texts.map((text) => {
        const out = new Float32Array(dim);
        const tokens =
            String(text || " ").match(/[\u3040-\u30ff\u3400-\u9fff]+|[A-Za-z0-9]+/g) || [" "];
        const scale = 1 / Math.sqrt(Math.max(1, tokens.length));
        for (const t of tokens) {
            const h = crypto.createHash("sha256").update(t, "utf8").digest();
            for (let i = 0; i < dim; i += 1) {
                out[i] += (h[i % h.length] / 127.5 - 1) * scale;
            }
        }
        return l2normalize(out);
    });
}

function sparkBase(env: NodeJS.ProcessEnv = process.env): string {
    return (env[SPARK_URL_ENV] || "").trim().replace(/\/$/, "");
}

export async function embedViaSpark(
    texts: string[],
    opts: { env?: NodeJS.ProcessEnv; fetchImpl?: typeof fetch; model?: string } = {},
): Promise<Float32Array[]> {
    const env = opts.env || process.env;
    const base = sparkBase(env);
    if (!base) return embedStub(texts);
    const fetchImpl = opts.fetchImpl || globalThis.fetch;
    if (!fetchImpl) throw new Error("fetch unavailable for Spark embed");
    const model = (opts.model || env[SPARK_EMBED_MODEL_ENV] || "").trim() || "embed";
    const token = (env.SHINRAI_SPARK_TOKEN || env.SHINRAI_EMBED_TOKEN || "").trim();
    const out: Float32Array[] = [];
    for (const raw of texts) {
        const input = String(raw || " ").slice(0, 6000);
        const headers: Record<string, string> = {
            "Content-Type": "application/json",
            Accept: "application/json",
        };
        if (token) headers.Authorization = `Bearer ${token}`;
        const res = await fetchImpl(`${base}/v1/embed`, {
            method: "POST",
            headers,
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
        const body = (await res.json()) as { embeddings?: number[][] };
        const emb = body?.embeddings?.[0];
        if (!Array.isArray(emb) || !emb.length) {
            throw new Error("spark_embed_empty_vector");
        }
        out.push(l2normalize(Float32Array.from(emb)));
    }
    return out;
}

export async function localEmbed(
    texts: string[],
    opts: {
        forceStub?: boolean;
        env?: NodeJS.ProcessEnv;
        fetchImpl?: typeof fetch;
    } = {},
): Promise<{ vectors: Float32Array[]; stub: boolean; backend: string; dim: number }> {
    const env = opts.env || process.env;
    if (opts.forceStub || !sparkBase(env)) {
        const vectors = embedStub(texts);
        return { vectors, stub: true, backend: "embed_stub", dim: SPARK_EMBED_DIM };
    }
    const vectors = await embedViaSpark(texts, { env, fetchImpl: opts.fetchImpl });
    return {
        vectors,
        stub: false,
        backend: "spark-embed",
        dim: vectors[0]?.length || SPARK_EMBED_DIM,
    };
}
