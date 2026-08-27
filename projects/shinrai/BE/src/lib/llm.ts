/**
 * llm.ts — the single client for BE-side UTILITY LLM calls.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * NOT the agentic chat turn — that runs through the hermes runtime (agentRuntime.ts).
 * This is for the BE's own bounded, non-agentic calls. Two lanes, routed by model
 * name through the on-prem inference gateway:
 *
 *   GENIUS   — correctness-critical model (default "shinrai-genius",
 *              SHINRAI_GENIUS_URL / SHINRAI_GENIUS_MODEL). The
 *              correctness-critical brain: grading self-consistency, anything where
 *              a wrong answer has real cost.
 *   FAST-LANE — latency model (default "shinrai-fast", SHINRAI_FASTLANE_URL /
 *              SHINRAI_FASTLANE_MODEL). Low-stakes, latency-sensitive: email triage,
 *              rolling chat summaries, follow-up suggestions. Thinking OFF here
 *              (speed > deliberation for classification/summary); the runtime's
 *              web_research keeps thinking ON when needed (different surface).
 *
 * On-prem: both endpoints are local appliance/compose-internal; no cloud, no tenant egress
 * (invariant #4). Fast-lane FALLS BACK to genius when SHINRAI_FASTLANE_URL is unset
 * (degrade, never break). Under Spark/H200 cutover, fast-lane is intentionally unset
 * (B1 max_llm_residents=1) and genius points at the authenticated :8910 OpenAI proxy.
 * All callers stay fail-soft — a thrown error means "skip this enrichment", never
 * "break the request".
 *
 * SAMPLING POLICY (W0.2 — docs/CORPORATE-RAG-V2-PIPELINE.md §W0.2)
 * ----------------------------------------------------------------
 * `temperature` DEFAULTS TO 0. Safe-by-default: a lane that wants fluency opts UP
 * explicitly, rather than every correctness-critical lane having to remember to opt
 * down. The previous default of 0.3 applied to extraction and grading — at 0.3 the
 * sampler can flip a digit in a figure the model read correctly, which is a wrong
 * answer for reasons unrelated to retrieval or reasoning.
 *
 *   temperature 0   — extraction, grounded answers, grading, classification, routing
 *   temperature >0  — summaries, drafting, titles: fluency genuinely wants sampling
 *
 * `seed` pins the sampler. Set SHINRAI_LLM_SEED (or SHINRAI_EVAL_SEED) to make runs
 * reproducible; without it, every measured delta between two eval runs contains
 * sampling variance of unknown magnitude, which makes A/Bs uninterpretable rather
 * than merely imprecise. Callers that DEPEND on independent samples (grading
 * self-consistency) must pass their own distinct per-pass seed — see consistency.ts.
 */

import {
    gpuBusyBackoffMs,
    isRetryableGpuBusy,
    parseRetryAfterMs,
    peekResponseText,
    sleepMs,
} from "./agentParallelism.ts";

export interface LlmMessage {
    role: "system" | "user" | "assistant";
    content: string;
}

export interface LlmOpts {
    /** Prefer the Qwopus fast lane (low-stakes). Falls back to genius if unset. */
    fast?: boolean;
    /** Ask for `response_format: json_object` (load-bearing for the 26B; Qwopus honours it too). */
    json?: boolean;
    maxTokens?: number;
    /** Sampling temperature. DEFAULT 0 — opt UP for fluency lanes (see the header). */
    temperature?: number;
    /**
     * Pin the sampler for this call. Defaults to SHINRAI_LLM_SEED / SHINRAI_EVAL_SEED
     * when set. Pass an explicit value when a caller needs samples that are
     * reproducible AND independent of each other (grading self-consistency).
     */
    seed?: number;
    timeoutMs?: number;
    /** Fast-lane only: enable Qwopus reasoning. Default OFF for utility calls. */
    thinking?: boolean;
}

function trimSlash(u: string): string {
    return u.replace(/\/+$/, "");
}

/** Derive genius OpenAI base from Spark cutover host when GENIUS_URL unset. */
function geniusUrlFromSpark(): string | null {
    const spark = process.env.SHINRAI_SPARK_URL?.trim();
    if (!spark) return null;
    try {
        const u = new URL(spark);
        const proxyPort = process.env.H200_GENIUS_PROXY_PORT?.trim() || "8910";
        return trimSlash(`${u.protocol}//${u.hostname}:${proxyPort}/v1`);
    } catch {
        return null;
    }
}

export function geniusUrl(): string {
    const explicit = process.env.SHINRAI_GENIUS_URL?.trim();
    if (explicit) return trimSlash(explicit);
    const fromSpark = geniusUrlFromSpark();
    if (fromSpark) return fromSpark;
    // Legacy Product WS default — prefer cutover env in new deploys.
    return "http://127.0.0.1:8003/v1";
}

export function geniusModel(): string {
    return process.env.SHINRAI_GENIUS_MODEL?.trim() || "shinrai-genius";
}

/** The fast lane, or null when not configured (→ caller uses genius). */
export function fastlaneUrl(): string | null {
    const u = process.env.SHINRAI_FASTLANE_URL;
    return u && u.trim() ? trimSlash(u) : null;
}

export function fastlaneModel(): string {
    return process.env.SHINRAI_FASTLANE_MODEL?.trim() || "shinrai-fast";
}

/**
 * The process-wide sampler seed, or null when unpinned (today's behavior).
 * A non-integer or negative value is IGNORED rather than sent — a malformed seed
 * silently changing sampling would be worse than no seed at all.
 */
export function defaultSeed(): number | null {
    const raw = (process.env.SHINRAI_LLM_SEED ?? process.env.SHINRAI_EVAL_SEED ?? "").trim();
    if (!raw) return null;
    const n = Number(raw);
    return Number.isInteger(n) && n >= 0 ? n : null;
}

function llmAuthHeaders(): Record<string, string> {
    const key =
        process.env.SHINRAI_GENIUS_API_KEY?.trim() ||
        process.env.OPENAI_API_KEY?.trim() ||
        process.env.SHINRAI_SPARK_TOKEN?.trim() ||
        "";
    const headers: Record<string, string> = { "Content-Type": "application/json" };
    if (key) headers.Authorization = `Bearer ${key}`;
    return headers;
}

/**
 * One bounded chat completion. THROWS on any non-200 OR network/abort error —
 * every caller MUST be fail-soft (try/catch → skip the enrichment). Returns the
 * message content (or "" when the body has no choices) on success.
 */
export async function llmComplete(messages: LlmMessage[], opts: LlmOpts = {}): Promise<string> {
    const useFast = opts.fast === true && fastlaneUrl() !== null;
    const base = useFast ? (fastlaneUrl() as string) : geniusUrl();
    const model = useFast ? fastlaneModel() : geniusModel();
    const timeoutMs = opts.timeoutMs ?? (useFast ? 60_000 : 120_000);

    const body: Record<string, unknown> = {
        model,
        max_tokens: opts.maxTokens ?? 1024,
        // Deterministic by default — fluency lanes opt UP (see the header policy).
        temperature: opts.temperature ?? 0,
        messages,
    };
    const seed = opts.seed ?? defaultSeed();
    if (seed !== null && seed !== undefined) body.seed = seed;
    if (opts.json) body.response_format = { type: "json_object" };
    if (useFast) {
        // Qwopus: thinking OFF by default for utility calls (speed). On the runtime
        // side web_research opts INTO thinking; here we want the fast, terse answer.
        body.chat_template_kwargs = { enable_thinking: opts.thinking === true };
    }

    const signal = AbortSignal.timeout(timeoutMs);
    let res: Response | undefined;
    for (let attempt = 0; attempt < 8; attempt++) {
        res = await fetch(`${base}/chat/completions`, {
            method: "POST",
            headers: llmAuthHeaders(),
            signal,
            body: JSON.stringify(body),
        });
        if (res.ok) break;
        const peek = await peekResponseText(res);
        if (!isRetryableGpuBusy(res.status, peek) || attempt + 1 >= 8) break;
        await sleepMs(gpuBusyBackoffMs(attempt, parseRetryAfterMs(peek)), signal);
    }
    if (!res || !res.ok) {
        throw new Error(`llm ${useFast ? "fastlane" : "genius"} ${res?.status ?? "failed"}`);
    }
    const data = (await res.json()) as { choices?: { message?: { content?: string } }[] };
    return data.choices?.[0]?.message?.content ?? "";
}
