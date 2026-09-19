/**
 * contextualPrefix.ts — Stage 3.4 ingest-time situating sentence.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * One fast-lane call per chunk at index time. The result is attached as
 * `retrieval_prefix` and GBrain bakes it into `retrieval_text` only.
 * Cited `content` is never rewritten (TRUST).
 *
 * Default OFF (`SHINRAI_INGEST_CONTEXTUAL_PREFIX=1` to enable). No fast-lane
 * URL → skip (do not hammer genius). Any model error → that chunk indexes
 * without a prefix (identity header still applies).
 */
import { brainBaseUrl, index, type IndexArgs } from "./gbrainClient.ts";
import { fastlaneUrl, llmComplete, type LlmMessage, type LlmOpts } from "./llm.ts";

export const RETRIEVAL_PREFIX_MAX = 400;
const PREFIX_CONCURRENCY = 4;
const PREFIX_TIMEOUT_MS = 12_000;
const PREFIX_MAX_TOKENS = 96;
const EXCERPT_MAX = 1200;

export function contextualPrefixEnabled(
    raw: string | undefined = process.env.SHINRAI_INGEST_CONTEXTUAL_PREFIX,
): boolean {
    return raw === "1";
}

export function sanitizeRetrievalPrefix(raw: unknown): string | undefined {
    if (typeof raw !== "string") return undefined;
    let s = raw.replace(/```[\s\S]*?```/g, " ").replace(/\s+/g, " ").trim();
    if (
        (s.startsWith('"') && s.endsWith('"')) ||
        (s.startsWith("'") && s.endsWith("'"))
    ) {
        s = s.slice(1, -1).trim();
    }
    if (!s) return undefined;
    return s.slice(0, RETRIEVAL_PREFIX_MAX);
}

function identityLine(identity: unknown): string {
    if (!identity || typeof identity !== "object" || Array.isArray(identity)) return "";
    const o = identity as Record<string, unknown>;
    const bits: string[] = [];
    if (typeof o.issuer === "string" && o.issuer.trim()) bits.push(o.issuer.trim());
    if (typeof o.title_text === "string" && o.title_text.trim()) bits.push(o.title_text.trim());
    const period = o.period;
    if (period && typeof period === "object" && !Array.isArray(period)) {
        const p = period as Record<string, unknown>;
        if (typeof p.fy === "number" && Number.isInteger(p.fy)) bits.push(`FY${p.fy}`);
        if (typeof p.quarter === "string" && p.quarter.trim()) bits.push(p.quarter.trim());
        if (typeof p.date === "string" && p.date.trim()) bits.push(p.date.trim());
    }
    return bits.join(" | ");
}

export function buildContextualPrefixMessages(
    chunk: { content: string; section_path?: string },
    identity?: unknown,
): LlmMessage[] {
    const ident = identityLine(identity);
    const section =
        typeof chunk.section_path === "string" && chunk.section_path.trim()
            ? chunk.section_path.trim()
            : "";
    const excerpt = chunk.content.slice(0, EXCERPT_MAX);
    return [
        {
            role: "system",
            content:
                "Situate this excerpt within its document in 1-2 sentences. " +
                "State the issuing organization, the period, and the section if known. " +
                "Do not add facts that are not in the excerpt or identity. " +
                "Do not copy the excerpt. Do not cite. Plain text only.",
        },
        {
            role: "user",
            content:
                (ident ? `Identity: ${ident}\n` : "") +
                (section ? `Section: ${section}\n` : "") +
                `Excerpt:\n${excerpt}`,
        },
    ];
}

export interface ContextualPrefixOpts {
    complete?: (messages: LlmMessage[], opts?: LlmOpts) => Promise<string>;
    enabled?: boolean;
    fastlaneUrl?: string | null;
}

async function mapPool<T, R>(
    items: T[],
    n: number,
    fn: (item: T, i: number) => Promise<R>,
): Promise<R[]> {
    const out: R[] = new Array(items.length);
    let next = 0;
    const workers = Array.from({ length: Math.min(n, items.length) }, async () => {
        while (true) {
            const i = next++;
            if (i >= items.length) return;
            out[i] = await fn(items[i], i);
        }
    });
    await Promise.all(workers);
    return out;
}

/**
 * Attach a retrieval-only situating prefix to each chunk. Never rewrites
 * `content`. Fail-soft: errors and empty model output leave the chunk as-is.
 */
export async function attachContextualPrefixes<
    T extends { content: string; section_path?: string },
>(
    chunks: T[],
    identity?: unknown,
    opts: ContextualPrefixOpts = {},
): Promise<(T & { retrieval_prefix?: string })[]> {
    const enabled = opts.enabled ?? contextualPrefixEnabled();
    const fast = opts.fastlaneUrl !== undefined ? opts.fastlaneUrl : fastlaneUrl();
    if (!enabled || !fast || chunks.length === 0) return chunks;
    const complete = opts.complete ?? llmComplete;
    return mapPool(chunks, PREFIX_CONCURRENCY, async (ch) => {
        try {
            const raw = await complete(buildContextualPrefixMessages(ch, identity), {
                fast: true,
                maxTokens: PREFIX_MAX_TOKENS,
                timeoutMs: PREFIX_TIMEOUT_MS,
                temperature: 0,
            });
            const prefix = sanitizeRetrievalPrefix(raw);
            return prefix ? { ...ch, retrieval_prefix: prefix } : ch;
        } catch {
            return ch;
        }
    });
}

/** Fail-soft wrap for GBrain /index args. Default OFF; never rewrites content. */
export async function withContextualIndexArgs(args: IndexArgs): Promise<IndexArgs> {
    const chunks = await attachContextualPrefixes(
        args.chunks as { content: string; section_path?: string }[],
        args.identity,
    );
    return { ...args, chunks };
}
