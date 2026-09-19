/**
 * sparkAliasEnsure.ts — cold-promote a Spark alias before OpenAI engine ports.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Multimodal vision still hits the Spark-managed OpenAI chat surface on the
 * resident engine (typically :8083). That port cannot cold-load an idle alias —
 * only the gateway (:8900) can, via request-path residency on /v1/generate.
 *
 * Mirrors `factory/vision/factory_vlm_spark.ensure_factory_vlm_ready` for Core BE
 * callers (Education handwriting reader, optional Qwen doc / PixelRAG lanes).
 *
 * Uses a dedicated long-timeout fetch — NOT sparkClient.sparkFetch — because the
 * default SHINRAI_SPARK_TIMEOUT_MS (30s) aborts a real cold promote under GPU load.
 */
export const FACTORY_VLM_ALIAS = "factory-vlm";

const DEFAULT_ENSURE_TIMEOUT_MS = 600_000;

export function sparkManagedOpenAiUrl(url: string | null | undefined): boolean {
    return (url ?? "").toLowerCase().includes(":8083");
}

function sparkBaseUrl(): string {
    return (process.env.SHINRAI_SPARK_URL || "").trim().replace(/\/+$/, "");
}

function sparkToken(): string {
    return (
        process.env.SHINRAI_SPARK_TOKEN ||
        process.env.SHINRAI_EDUCATION_VISION_API_KEY ||
        process.env.OPENAI_API_KEY ||
        process.env.SHINRAI_GENIUS_API_KEY ||
        ""
    ).trim();
}

/** Bearer headers for OpenAI chat on a Spark-managed engine port. */
export function sparkOpenAiAuthHeaders(): Record<string, string> {
    const token = sparkToken();
    if (!token) return {};
    return { Authorization: `Bearer ${token}` };
}

function ensureTimeoutMs(): number {
    const ms = Number.parseInt(process.env.SHINRAI_SPARK_ENSURE_TIMEOUT_MS || "", 10);
    if (Number.isFinite(ms) && ms >= 5_000) return Math.min(ms, 900_000);
    const s = Number.parseFloat(
        process.env.FACTORY_VLM_ENSURE_TIMEOUT || process.env.FACTORY_SPARK_ENSURE_TIMEOUT_S || "",
    );
    if (Number.isFinite(s) && s >= 5) return Math.min(Math.round(s * 1000), 900_000);
    return DEFAULT_ENSURE_TIMEOUT_MS;
}

function combineSignal(parent?: AbortSignal): AbortSignal {
    const timeout = AbortSignal.timeout(ensureTimeoutMs());
    if (parent && typeof AbortSignal.any === "function") {
        return AbortSignal.any([parent, timeout]);
    }
    return timeout;
}

type StatusDoc = {
    aliases?: Array<{ alias?: unknown; digest?: unknown; bound?: unknown }>;
    models?: Array<{ digest?: unknown; state?: unknown; ready?: unknown }>;
};

async function statusAliasReady(
    base: string,
    headers: Record<string, string>,
    alias: string,
    signal: AbortSignal,
): Promise<{ ready: boolean; detail: string }> {
    const res = await fetch(`${base}/v1/status`, { headers, signal });
    if (!res.ok) return { ready: false, detail: `spark_status_http_${res.status}` };
    let doc: StatusDoc;
    try {
        doc = (await res.json()) as StatusDoc;
    } catch {
        return { ready: false, detail: "spark_status_bad_json" };
    }
    const aliases = Array.isArray(doc.aliases) ? doc.aliases : [];
    const models = new Map<string, { state: string; ready: boolean }>();
    for (const m of Array.isArray(doc.models) ? doc.models : []) {
        if (!m || typeof m !== "object") continue;
        const digest = String(m.digest ?? "");
        if (!digest) continue;
        models.set(digest, {
            state: String(m.state ?? "").toLowerCase(),
            ready: Boolean(m.ready),
        });
    }
    const bound = aliases.find((row) => row && String(row.alias) === alias);
    if (!bound || !bound.bound) {
        return { ready: false, detail: `${alias}_alias_unbound` };
    }
    const digest = String(bound.digest ?? "");
    const rec = models.get(digest) || { state: "", ready: false };
    const ready =
        rec.ready || rec.state === "ready" || rec.state === "serving" || rec.state === "device_ready";
    if (ready) return { ready: true, detail: `${alias}_ready:${rec.state || "ready"}` };
    return { ready: false, detail: `${alias}_state:${rec.state || "unknown"}` };
}

async function drainSse(res: Response): Promise<void> {
    try {
        if (!res.body) {
            await res.text().catch(() => "");
            return;
        }
        const reader = res.body.getReader();
        // eslint-disable-next-line no-constant-condition
        while (true) {
            const { done } = await reader.read();
            if (done) break;
        }
    } catch {
        // drain best-effort
    }
}

async function promoteAlias(
    base: string,
    headers: Record<string, string>,
    alias: string,
    signal: AbortSignal,
): Promise<{ ok: boolean; detail: string }> {
    const body = JSON.stringify({
        model: alias,
        prompt: "OK",
        max_tokens: 4,
        stream: true,
    });
    let gen = await fetch(`${base}/v1/generate`, {
        method: "POST",
        headers,
        body,
        signal,
    });
    if (gen.status === 429 || gen.status === 503) {
        for (let attempt = 0; attempt < 6; attempt++) {
            await new Promise((r) => setTimeout(r, Math.min(8000, 400 * 2 ** attempt)));
            gen = await fetch(`${base}/v1/generate`, {
                method: "POST",
                headers,
                body,
                signal,
            });
            if (gen.status !== 429 && gen.status !== 503) break;
        }
    }
    if (gen.status >= 400) {
        const text = await gen.text().catch(() => "");
        return { ok: false, detail: `spark_ensure_http_${gen.status}:${text.slice(0, 240)}` };
    }
    await drainSse(gen);
    return { ok: true, detail: "spark_ensure_generate_ok" };
}

/**
 * Promote/verify a Spark alias before OpenAI vision on a managed engine port.
 *
 * When ``SHINRAI_SPARK_URL`` is unset:
 * - Spark engine port :8083 → ``{ ok: false, detail: "spark_url_required..." }``
 * - legacy sidecar (e.g. :8009) → ``{ ok: true, detail: "spark_ensure_skipped" }``
 */
export async function ensureSparkAliasReady(
    alias: string,
    opts: { openaiUrl?: string | null; signal?: AbortSignal } = {},
): Promise<{ ok: boolean; detail: string }> {
    const base = sparkBaseUrl();
    if (!base) {
        if (sparkManagedOpenAiUrl(opts.openaiUrl)) {
            return { ok: false, detail: "spark_url_required_for_alias" };
        }
        return { ok: true, detail: "spark_ensure_skipped" };
    }
    const token = sparkToken();
    if (!token) return { ok: false, detail: "spark_token_missing" };

    const headers: Record<string, string> = {
        Authorization: `Bearer ${token}`,
        "Content-Type": "application/json",
        Accept: "application/json",
    };
    const signal = combineSignal(opts.signal);

    try {
        const first = await statusAliasReady(base, headers, alias, signal);
        if (first.ready) return { ok: true, detail: first.detail };

        const promoted = await promoteAlias(base, headers, alias, signal);
        if (!promoted.ok) return { ok: false, detail: promoted.detail };

        const second = await statusAliasReady(base, headers, alias, signal);
        if (second.ready) return { ok: true, detail: second.detail };
        return { ok: false, detail: second.detail || `${alias}_not_ready` };
    } catch (err) {
        return {
            ok: false,
            detail: `spark_unreachable:${err instanceof Error ? err.message : String(err)}`,
        };
    }
}

/** Convenience: promote the shared Factory/Education vision alias ``factory-vlm``. */
export async function ensureFactoryVlmReady(
    opts: { openaiUrl?: string | null; signal?: AbortSignal } = {},
): Promise<{ ok: boolean; detail: string }> {
    return ensureSparkAliasReady(FACTORY_VLM_ALIAS, opts);
}
