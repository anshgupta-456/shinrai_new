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
 *   FAST-LANE — latency model (default "sarkaar-basic", SHINRAI_FASTLANE_URL /
 *              SHINRAI_FASTLANE_MODEL). Low-stakes, latency-sensitive: email triage,
 *              rolling chat summaries, follow-up suggestions. Thinking OFF here
 *              (speed > deliberation for classification/summary); the runtime's
 *              web_research keeps thinking ON when needed (different surface).
 *
 * On-prem: both endpoints are local appliance/compose-internal; no cloud, no tenant egress
 * (invariant #4). Fast-lane FALLS BACK to genius when SHINRAI_FASTLANE_URL is unset
 * (degrade, never break). All callers stay fail-soft — a thrown error means "skip
 * this enrichment", never "break the request".
 */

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
    temperature?: number;
    timeoutMs?: number;
    /** Fast-lane only: enable Qwopus reasoning. Default OFF for utility calls. */
    thinking?: boolean;
}

function trimSlash(u: string): string {
    return u.replace(/\/+$/, "");
}

export function geniusUrl(): string {
    return trimSlash(process.env.SHINRAI_GENIUS_URL || "http://127.0.0.1:8003/v1");
}

export function geniusModel(): string {
    return process.env.SHINRAI_GENIUS_MODEL?.trim() || "sarkaar-genius";
}

/** The fast lane, or null when not configured (→ caller uses genius). */
export function fastlaneUrl(): string | null {
    const u = process.env.SHINRAI_FASTLANE_URL;
    return u && u.trim() ? trimSlash(u) : null;
}

export function fastlaneModel(): string {
    return process.env.SHINRAI_FASTLANE_MODEL?.trim() || "sarkaar-basic";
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
        temperature: opts.temperature ?? 0.3,
        messages,
    };
    if (opts.json) body.response_format = { type: "json_object" };
    if (useFast) {
        // Qwopus: thinking OFF by default for utility calls (speed). On the runtime
        // side web_research opts INTO thinking; here we want the fast, terse answer.
        body.chat_template_kwargs = { enable_thinking: opts.thinking === true };
    }

    const res = await fetch(`${base}/chat/completions`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        signal: AbortSignal.timeout(timeoutMs),
        body: JSON.stringify(body),
    });
    if (!res.ok) throw new Error(`llm ${useFast ? "fastlane" : "genius"} ${res.status}`);
    const data = (await res.json()) as { choices?: { message?: { content?: string } }[] };
    return data.choices?.[0]?.message?.content ?? "";
}

/**
 * llmSelfCorrect — the "self-correcting small model" (reflexion) the founder wants for
 * the DEFAULT (non-super-genius) tier: a thinking small model that drafts, critiques its
 * OWN draft, then revises — compensating for a 4B's depth gap on bilingual/nuanced work
 * without escalating to the 26B (which stays reserved for reports / super-genius tasks).
 *
 * THREE fast-lane calls (thinking ON): draft → self-critique → revise. ~3× the latency of
 * a single call but markedly higher quality. Fail-soft: if the critique/revise step fails,
 * returns the best content we have (never throws past the draft succeeding). For JSON-shape
 * tasks pass json:true on the draft+revise; the critique is always free-form.
 */
export async function llmSelfCorrect(
    prompt: string,
    opts: { json?: boolean; maxTokens?: number; temperature?: number; timeoutMs?: number } = {},
): Promise<string> {
    const base = { fast: true as const, thinking: true, maxTokens: opts.maxTokens ?? 4096, temperature: opts.temperature, timeoutMs: opts.timeoutMs ?? 90_000 };
    const draft = await llmComplete([{ role: "user", content: prompt }], { ...base, json: opts.json });
    if (!draft.trim()) return draft;
    let critique = "";
    try {
        critique = await llmComplete(
            [{ role: "user", content:
                "You are a strict reviewer. Critically check the draft answer below against the instruction for: " +
                "(1) factual accuracy + any REQUIRED element the instruction asked for that is missing; " +
                "(2) Japanese keigo/business register appropriateness (when the answer is Japanese); " +
                "(3) unsupported claims / hallucination; (4) missing computations or concrete values. " +
                "List ONLY concrete fixes as bullet points; if the draft is already correct, reply exactly 'NO FIXES'.\n\n" +
                `INSTRUCTION:\n${prompt}\n\nDRAFT:\n${draft}` }],
            { ...base, json: false, maxTokens: 3000 },
        );
    } catch {
        return draft; // critique failed → ship the draft (fail-soft)
    }
    if (!critique.trim() || /\bNO FIXES\b/i.test(critique) || /修正不要/.test(critique)) return draft;
    try {
        const revised = await llmComplete(
            [{ role: "user", content:
                `INSTRUCTION:\n${prompt}\n\nYOUR DRAFT:\n${draft}\n\nREVIEW NOTES:\n${critique}\n\n` +
                "Produce ONLY the improved final answer incorporating every fix (do not list the fixes)." }],
            { ...base, json: opts.json },
        );
        return revised.trim() ? revised : draft;
    } catch {
        return draft; // revise failed → ship the draft
    }
}
