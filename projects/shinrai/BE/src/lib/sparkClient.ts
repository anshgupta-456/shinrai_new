/**
 * sparkClient.ts — THE single BE→Spark HTTP seam (Platform Integration Phase C/D).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Talks ONLY to Spark's public gateway. Never imports `spark.*` internals.
 * Spark Phase 3 is frozen — this adapter is the product-side wire only.
 *
 *   SHINRAI_SPARK_URL   — gateway base; unset → OFF
 *   SHINRAI_SPARK_TOKEN — optional Bearer (TokenIdentityProvider) — single-tenant fallback
 *   SHINRAI_SPARK_TOKEN_MAP — JSON coreTenantId→token (multi-tenant; see sparkIdentity.ts)
 *   SHINRAI_SPARK_REQUIRE_MAP=1 — fail-closed if tenant missing from map
 *   SHINRAI_SPARK_TIMEOUT_MS — default 30000
 *   SHINRAI_SPARK_TLS_INSECURE — "1" only for local self-signed (never production)
 *
 * Chat remains hermes→genius. Product OCR remains Unlimited-OCR/Paddle.
 *
 * Note: Spark POST /v1/generate always streams SSE when admitted (body.stream is
 * ignored by the gateway). Non-streaming helpers aggregate SSE here.
 */
import {
    gpuBusyBackoffMs,
    isRetryableGpuBusy,
    parseRetryAfterMs,
    peekResponseText,
    sleepMs,
    withSparkPostSlot,
} from "./agentParallelism.ts";
import {
    resolveSparkAuth,
    sparkAuthConfigured,
    coreSparkIdentityFromAuth,
    describeSparkBinding,
    type CoreSparkIdentity,
    SparkIdentityError,
} from "./sparkIdentity.ts";

export {
    resolveSparkAuth,
    sparkAuthConfigured,
    coreSparkIdentityFromAuth,
    describeSparkBinding,
    SparkIdentityError,
};
export type { CoreSparkIdentity };

export class SparkUnavailable extends Error {
    readonly status?: number;
    readonly code?: string;
    readonly requestId?: string | null;

    constructor(
        message: string,
        opts?: { status?: number; code?: string; requestId?: string | null },
    ) {
        super(message);
        this.name = "SparkUnavailable";
        this.status = opts?.status;
        this.code = opts?.code;
        this.requestId = opts?.requestId;
    }
}

/** Product-facing error after mapping Spark HTTP / ErrorResponse. */
export class SparkProductError extends Error {
    readonly httpStatus: number;
    readonly sparkCode?: string;
    readonly requestId?: string | null;
    readonly retryAfterMs?: number | null;

    constructor(
        message: string,
        opts: {
            httpStatus: number;
            sparkCode?: string;
            requestId?: string | null;
            retryAfterMs?: number | null;
        },
    ) {
        super(message);
        this.name = "SparkProductError";
        this.httpStatus = opts.httpStatus;
        this.sparkCode = opts.sparkCode;
        this.requestId = opts.requestId;
        this.retryAfterMs = opts.retryAfterMs;
    }
}

export type SparkHealth = {
    status: string;
    components: Record<string, string>;
};

export type SparkEmbedResult = {
    request_id: string;
    dimensions: number;
    embeddings: number[][];
    tokens: number;
};

export type SparkRerankResult = {
    request_id: string;
    results: Array<{ index: number; relevance_score: number }>;
    tokens: number;
};

export type SparkGenerateResult = {
    request_id: string;
    model: string;
    text: string;
    tokens: number;
    finish_reason: string;
};

export type SparkGenerateChunk = {
    request_id: string;
    sequence: number;
    text: string;
    tokens: number;
    finish_reason: string | null;
};

export type SparkOcrResult = {
    request_id: string;
    text: string;
    tokens: number;
};

export type SparkHealthReport = {
    configured: boolean;
    reachable: boolean;
    live: boolean;
    base_url: string | null;
    latency_ms: number | null;
    status?: string;
    components?: Record<string, string>;
    authentication: "none" | "bearer" | "unknown";
    supported_endpoints: string[];
    api_surface: "spark.gateway.v1";
    failure_reason?: string;
};

const PUBLIC_ENDPOINTS = [
    "GET /health",
    "GET /health/live",
    "GET /health/ready",
    "POST /v1/generate",
    "POST /v1/embed",
    "POST /v1/rerank",
    "POST /v1/ocr",
] as const;

function baseUrl(): string | null {
    const raw = (process.env.SHINRAI_SPARK_URL || "").trim();
    if (!raw) return null;
    return raw.replace(/\/+$/, "");
}

function timeoutMs(): number {
    const n = Number(process.env.SHINRAI_SPARK_TIMEOUT_MS);
    return Number.isFinite(n) && n > 0 ? n : 30_000;
}

function authHeaders(identity?: CoreSparkIdentity): Record<string, string> {
    const h: Record<string, string> = {
        "Content-Type": "application/json",
        Accept: "application/json",
    };
    if (identity) {
        const bound = resolveSparkAuth(identity);
        h.Authorization = `Bearer ${bound.token}`;
        return h;
    }
    const token = (process.env.SHINRAI_SPARK_TOKEN || "").trim();
    if (token) h.Authorization = `Bearer ${token}`;
    return h;
}

function authMode(): SparkHealthReport["authentication"] {
    return sparkAuthConfigured() ? "bearer" : "none";
}

async function readErrorBody(res: Response): Promise<{
    code?: string;
    message?: string;
    request_id?: string | null;
    retry_after_ms?: number | null;
}> {
    try {
        const j = (await res.json()) as Record<string, unknown>;
        return {
            code: typeof j.code === "string" ? j.code : undefined,
            message: typeof j.message === "string" ? j.message : undefined,
            request_id: typeof j.request_id === "string" ? j.request_id : null,
            retry_after_ms: typeof j.retry_after_ms === "number" ? j.retry_after_ms : null,
        };
    } catch {
        return {};
    }
}

/** Map Spark gateway HTTP into a product-facing error (no internal state leaked). */
export async function mapSparkHttpError(res: Response): Promise<never> {
    const body = await readErrorBody(res);
    const httpStatus =
        res.status === 401 || res.status === 403
            ? 502
            : res.status === 429
              ? 429
              : res.status === 503 || res.status === 202
                ? 503
                : res.status >= 500
                  ? 502
                  : res.status >= 400
                    ? 502
                    : 502;
    throw new SparkProductError(body.message || `spark HTTP ${res.status}`, {
        httpStatus,
        sparkCode: body.code,
        requestId: body.request_id,
        retryAfterMs: body.retry_after_ms,
    });
}

type SparkFetchInit = RequestInit & { identity?: CoreSparkIdentity };

const SPARK_BUSY_ATTEMPTS = 8;

async function sparkFetchOnce(path: string, init?: SparkFetchInit): Promise<Response> {
    const base = baseUrl();
    if (!base) throw new SparkUnavailable("SHINRAI_SPARK_URL not configured");
    const { identity, ...rest } = init || {};
    const parent = rest.signal;
    const timeout = AbortSignal.timeout(timeoutMs());
    const signal =
        parent && typeof AbortSignal.any === "function"
            ? AbortSignal.any([parent, timeout])
            : parent ?? timeout;
    try {
        return await fetch(`${base}${path}`, {
            ...rest,
            headers: {
                ...authHeaders(identity),
                ...(rest.headers as Record<string, string> | undefined),
            },
            signal,
        });
    } catch (err) {
        if (err instanceof Error && err.name === "AbortError") {
            throw new SparkProductError("spark request cancelled or timed out", {
                httpStatus: 504,
                sparkCode: "spark.request.timeout",
            });
        }
        throw new SparkUnavailable(`spark request failed: ${String(err)}`);
    }
}

/** Health stays fail-fast. POSTs wait in a FIFO slot and retry Spark 503/429. */
async function sparkFetch(path: string, init?: SparkFetchInit): Promise<Response> {
    const method = String(init?.method || "GET").toUpperCase();
    const queue = method !== "GET" && !path.startsWith("/health");
    if (!queue) return sparkFetchOnce(path, init);

    const parent = init?.signal;
    for (let attempt = 0; attempt < SPARK_BUSY_ATTEMPTS; attempt++) {
        const res = await withSparkPostSlot(() => sparkFetchOnce(path, init));
        if (res.ok) return res;
        if (attempt + 1 >= SPARK_BUSY_ATTEMPTS) return res;
        const peek = await peekResponseText(res);
        if (!isRetryableGpuBusy(res.status, peek) || attempt + 1 >= SPARK_BUSY_ATTEMPTS) return res;
        await sleepMs(gpuBusyBackoffMs(attempt, parseRetryAfterMs(peek)), parent ?? undefined);
    }
    return sparkFetchOnce(path, init);
}

function sessionFields(opts: {
    identity?: CoreSparkIdentity;
    session_id?: string;
}): { session_id?: string } {
    if (opts.session_id) return { session_id: opts.session_id };
    if (opts.identity) return { session_id: resolveSparkAuth(opts.identity).sessionId };
    return {};
}

export function sparkConfigured(): boolean {
    return baseUrl() !== null;
}

export function sparkBaseUrl(): string | null {
    return baseUrl();
}

/** GET /health/ready */
/**
 * Raw operator status. Exported because the alias rows carry each role's declared
 * chat framing, and the seam needs it to render a prompt.
 *
 * Goes through sparkFetch so it inherits the Bearer token: /v1/status is 401 without
 * one. A first attempt at this used a bare fetch, and the 401 surfaced as "no template
 * declared" — which would have silently disabled every seam surface, the exact failure
 * the manifest work exists to remove.
 */
export async function sparkStatus(signal?: AbortSignal): Promise<Record<string, unknown>> {
    const res = await sparkFetch("/v1/status", { ...(signal ? { signal } : {}) });
    if (!res.ok) await mapSparkHttpError(res);
    return (await res.json()) as Record<string, unknown>;
}

export async function sparkHealth(signal?: AbortSignal): Promise<SparkHealth> {
    const res = await sparkFetch("/health/ready", { signal });
    if (!res.ok) await mapSparkHttpError(res);
    const body = (await res.json()) as SparkHealth;
    if (!body || typeof body.status !== "string") {
        throw new SparkUnavailable("spark health returned malformed body");
    }
    return body;
}

/**
 * Extended health report for Core `/health.spark` — no internal scheduler/residency.
 */
export async function sparkHealthReport(): Promise<SparkHealthReport> {
    const url = baseUrl();
    const base: SparkHealthReport = {
        configured: Boolean(url),
        reachable: false,
        live: false,
        base_url: url,
        latency_ms: null,
        authentication: authMode(),
        supported_endpoints: [...PUBLIC_ENDPOINTS],
        api_surface: "spark.gateway.v1",
    };
    if (!url) {
        return { ...base, failure_reason: "SHINRAI_SPARK_URL unset" };
    }
    const t0 = performance.now();
    try {
        const h = await sparkHealth();
        const latency_ms = Math.round(performance.now() - t0);
        const live = h.status === "ok" || h.status === "degraded";
        return {
            ...base,
            reachable: true,
            live,
            latency_ms,
            status: h.status,
            components: h.components,
            failure_reason: live ? undefined : `spark status=${h.status}`,
        };
    } catch (err) {
        const latency_ms = Math.round(performance.now() - t0);
        return {
            ...base,
            reachable: false,
            live: false,
            latency_ms,
            failure_reason: err instanceof Error ? err.message : String(err),
        };
    }
}

/** @deprecated use sparkHealthReport */
export async function sparkHealthProbe(): Promise<{
    configured: boolean;
    base_url: string | null;
    live: boolean;
    status?: string;
    error?: string;
}> {
    const r = await sparkHealthReport();
    return {
        configured: r.configured,
        base_url: r.base_url,
        live: r.live,
        status: r.status,
        error: r.failure_reason,
    };
}

export async function sparkEmbed(opts: {
    model: string;
    input: string;
    workload_class?: string;
    session_id?: string;
    identity?: CoreSparkIdentity;
    signal?: AbortSignal;
}): Promise<SparkEmbedResult> {
    const res = await sparkFetch("/v1/embed", {
        method: "POST",
        signal: opts.signal,
        identity: opts.identity,
        body: JSON.stringify({
            model: opts.model,
            input: opts.input,
            workload_class: opts.workload_class ?? "interactive",
            ...sessionFields(opts),
        }),
    });
    if (!res.ok) await mapSparkHttpError(res);
    const body = (await res.json()) as SparkEmbedResult;
    if (!Array.isArray(body.embeddings) || body.embeddings.length < 1) {
        throw new SparkUnavailable("spark embed returned no embeddings");
    }
    return body;
}

export async function sparkEmbedMany(
    model: string,
    inputs: string[],
    opts?: { signal?: AbortSignal; identity?: CoreSparkIdentity },
): Promise<number[][]> {
    const out: number[][] = [];
    for (const input of inputs) {
        const one = await sparkEmbed({
            model,
            input: input || " ",
            signal: opts?.signal,
            identity: opts?.identity,
        });
        out.push(one.embeddings[0]!);
    }
    return out;
}

/**
 * Lightweight OpenAI-style embed adapter (BE-side only).
 * Accepts `input: string | string[]` and returns `{ data: [{ index, embedding }] }`.
 * Does not modify Spark — loops single-text `/v1/embed`.
 */
export async function sparkEmbedOpenAICompat(opts: {
    model: string;
    input: string | string[];
    signal?: AbortSignal;
    identity?: CoreSparkIdentity;
}): Promise<{
    object: "list";
    data: Array<{ object: "embedding"; index: number; embedding: number[] }>;
    model: string;
}> {
    const texts = Array.isArray(opts.input) ? opts.input : [opts.input];
    if (texts.length === 0) {
        throw new SparkProductError("embed input must be non-empty", { httpStatus: 400 });
    }
    const vectors = await sparkEmbedMany(opts.model, texts, {
        signal: opts.signal,
        identity: opts.identity,
    });
    return {
        object: "list",
        data: vectors.map((embedding, index) => ({
            object: "embedding" as const,
            index,
            embedding,
        })),
        model: opts.model,
    };
}

export async function sparkRerank(opts: {
    model: string;
    query: string;
    passages: string[];
    workload_class?: string;
    session_id?: string;
    identity?: CoreSparkIdentity;
    signal?: AbortSignal;
}): Promise<SparkRerankResult> {
    if (!opts.passages.length) {
        throw new SparkUnavailable("spark rerank requires at least one passage");
    }
    const res = await sparkFetch("/v1/rerank", {
        method: "POST",
        signal: opts.signal,
        identity: opts.identity,
        body: JSON.stringify({
            model: opts.model,
            query: opts.query,
            passages: opts.passages,
            workload_class: opts.workload_class ?? "interactive",
            ...sessionFields(opts),
        }),
    });
    if (!res.ok) await mapSparkHttpError(res);
    const body = (await res.json()) as SparkRerankResult;
    if (!Array.isArray(body.results)) {
        throw new SparkUnavailable("spark rerank returned malformed results");
    }
    return body;
}

/**
 * Adapter for product callers that use `documents` (GBrain / OpenAI-ish rerank).
 * Maps to Spark `passages` without changing Spark.
 */
export async function sparkRerankDocuments(opts: {
    model: string;
    query: string;
    documents: string[];
    signal?: AbortSignal;
    identity?: CoreSparkIdentity;
}): Promise<SparkRerankResult> {
    return sparkRerank({
        model: opts.model,
        query: opts.query,
        passages: opts.documents,
        signal: opts.signal,
        identity: opts.identity,
    });
}

async function* parseSseJsonLines(
    body: ReadableStream<Uint8Array>,
    signal?: AbortSignal,
): AsyncGenerator<SparkGenerateChunk> {
    const reader = body.getReader();
    const decoder = new TextDecoder();
    let buf = "";
    try {
        while (true) {
            if (signal?.aborted) {
                await reader.cancel();
                throw new SparkProductError("spark generate cancelled", {
                    httpStatus: 499,
                    sparkCode: "spark.request.cancelled",
                });
            }
            const { done, value } = await reader.read();
            if (done) break;
            buf += decoder.decode(value, { stream: true });
            const parts = buf.split("\n");
            buf = parts.pop() ?? "";
            for (const line of parts) {
                const trimmed = line.trim();
                if (!trimmed.startsWith("data:")) continue;
                const payload = trimmed.slice(5).trim();
                if (!payload || payload === "[DONE]") continue;
                const chunk = JSON.parse(payload) as SparkGenerateChunk;
                yield chunk;
            }
        }
    } finally {
        reader.releaseLock();
    }
}

/**
 * Stream generate chunks (Spark always SSE on admit).
 * Caller may abort via `signal` for cancellation.
 */
export async function* sparkGenerateStream(opts: {
    model: string;
    prompt: string;
    max_tokens?: number;
    workload_class?: string;
    session_id?: string;
    identity?: CoreSparkIdentity;
    stop?: string[];
    signal?: AbortSignal;
}): AsyncGenerator<SparkGenerateChunk> {
    const res = await sparkFetch("/v1/generate", {
        method: "POST",
        signal: opts.signal,
        identity: opts.identity,
        headers: { Accept: "text/event-stream" },
        body: JSON.stringify({
            model: opts.model,
            prompt: opts.prompt,
            max_tokens: opts.max_tokens ?? 256,
            stream: true,
            workload_class: opts.workload_class ?? "interactive",
            ...sessionFields(opts),
            ...(opts.stop ? { stop: opts.stop } : {}),
        }),
    });
    if (res.status === 202) {
        throw new SparkProductError("spark generate queued (not ready)", {
            httpStatus: 503,
            sparkCode: "spark.request.queued",
        });
    }
    if (!res.ok) await mapSparkHttpError(res);
    if (!res.body) {
        throw new SparkUnavailable("spark generate returned empty body");
    }
    yield* parseSseJsonLines(res.body, opts.signal);
}

/** Aggregate SSE into a single completion (product convenience). */
export async function sparkGenerate(opts: {
    model: string;
    prompt: string;
    max_tokens?: number;
    workload_class?: string;
    session_id?: string;
    identity?: CoreSparkIdentity;
    stop?: string[];
    signal?: AbortSignal;
}): Promise<SparkGenerateResult> {
    let text = "";
    let tokens = 0;
    let request_id = "";
    let finish_reason = "stop";
    for await (const chunk of sparkGenerateStream(opts)) {
        request_id = chunk.request_id || request_id;
        text += chunk.text;
        tokens = chunk.tokens;
        if (chunk.finish_reason) finish_reason = chunk.finish_reason;
    }
    return {
        request_id,
        model: opts.model,
        text,
        tokens,
        finish_reason,
    };
}

/**
 * Spark architectural OCR — NOT product Unlimited-OCR.
 * Optional backend only; product ingest must not call by default.
 */
export async function sparkOcr(opts: {
    model: string;
    input: string;
    workload_class?: string;
    session_id?: string;
    identity?: CoreSparkIdentity;
    signal?: AbortSignal;
}): Promise<SparkOcrResult> {
    const res = await sparkFetch("/v1/ocr", {
        method: "POST",
        signal: opts.signal,
        identity: opts.identity,
        body: JSON.stringify({
            model: opts.model,
            input: opts.input,
            workload_class: opts.workload_class ?? "interactive",
            ...sessionFields(opts),
        }),
    });
    if (!res.ok) await mapSparkHttpError(res);
    const body = (await res.json()) as SparkOcrResult;
    if (typeof body.text !== "string") {
        throw new SparkUnavailable("spark ocr returned malformed text");
    }
    return body;
}
