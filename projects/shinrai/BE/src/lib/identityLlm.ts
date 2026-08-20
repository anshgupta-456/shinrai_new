/**
 * identityLlm.ts — W4.1 ingest-time identity card LLM rung.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * One fast-lane JSON call when the sidecar card is `filename_fallback` (no
 * issuer in the body). Result merges into empty fields only. Cited `content`
 * and bbox are never rewritten (TRUST). GBrain never calls an LLM.
 *
 * Default OFF (`SHINRAI_INGEST_IDENTITY_LLM=1` to enable). No fast-lane URL
 * → skip. Any model error → keep the sidecar card.
 */
import type { IndexArgs } from "./gbrainClient.ts";
import { fastlaneUrl, llmComplete, type LlmMessage, type LlmOpts } from "./llm.ts";

const FIELD_MAX = 200;
const EXCERPT_MAX = 2500;
const TIMEOUT_MS = 12_000;
const MAX_TOKENS = 256;
const DOC_TYPES = new Set([
    "invoice",
    "quotation",
    "contract",
    "minutes",
    "policy",
    "spec",
    "report",
]);

export function identityLlmEnabled(
    raw: string | undefined = process.env.SHINRAI_INGEST_IDENTITY_LLM,
): boolean {
    return raw === "1";
}

export function needsIdentityLlm(identity: unknown): boolean {
    if (!identity || typeof identity !== "object" || Array.isArray(identity)) return true;
    const o = identity as Record<string, unknown>;
    if (o.source === "filename_fallback") return true;
    return typeof o.issuer !== "string" || !o.issuer.trim();
}

export function buildIdentityLlmMessages(excerpt: string, filename: string): LlmMessage[] {
    return [
        {
            role: "system",
            content:
                "Extract the document identity card as JSON. " +
                "Keys: issuer, title_text, doc_type, lang, period. " +
                "doc_type is one of invoice, quotation, contract, minutes, policy, spec, report. " +
                "lang is ja or en. period is {fy, quarter} when present. " +
                "Use only facts in the excerpt. Empty string if unknown. No markdown.",
        },
        {
            role: "user",
            content: `Filename: ${filename.slice(0, 200)}\nExcerpt:\n${excerpt.slice(0, EXCERPT_MAX)}`,
        },
    ];
}

export function parseIdentityLlm(raw: unknown): Record<string, unknown> | null {
    if (typeof raw !== "string" || !raw.trim()) return null;
    let parsed: unknown;
    try {
        parsed = JSON.parse(raw);
    } catch {
        const start = raw.indexOf("{");
        const end = raw.lastIndexOf("}");
        if (start < 0 || end <= start) return null;
        try {
            parsed = JSON.parse(raw.slice(start, end + 1));
        } catch {
            return null;
        }
    }
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) return null;
    const o = parsed as Record<string, unknown>;
    const out: Record<string, unknown> = {};
    const issuer = clip(o.issuer);
    if (issuer) out.issuer = issuer;
    const title = clip(o.title_text);
    if (title) out.title_text = title;
    const docType = typeof o.doc_type === "string" ? o.doc_type.trim().toLowerCase() : "";
    if (DOC_TYPES.has(docType)) out.doc_type = docType;
    if (o.lang === "ja" || o.lang === "en") out.lang = o.lang;
    const period = sanitizePeriod(o.period);
    if (period) out.period = period;
    return Object.keys(out).length > 0 ? out : null;
}

export function mergeIdentityCard(
    base: Record<string, unknown>,
    llm: Record<string, unknown>,
): Record<string, unknown> {
    const out: Record<string, unknown> = { ...base };
    let filledIssuer = false;
    if (!clip(out.issuer) && clip(llm.issuer)) {
        out.issuer = clip(llm.issuer);
        filledIssuer = true;
    }
    const fallback = out.source === "filename_fallback";
    const existingTitle = clip(out.title_text);
    if ((!existingTitle || fallback) && clip(llm.title_text)) {
        out.title_text = clip(llm.title_text);
    }
    if (!clip(out.doc_type) && clip(llm.doc_type)) out.doc_type = clip(llm.doc_type);
    if (out.lang !== "ja" && out.lang !== "en" && (llm.lang === "ja" || llm.lang === "en")) {
        out.lang = llm.lang;
    }
    const basePeriod = out.period && typeof out.period === "object" && !Array.isArray(out.period)
        ? (out.period as Record<string, unknown>)
        : null;
    const llmPeriod = llm.period && typeof llm.period === "object" && !Array.isArray(llm.period)
        ? (llm.period as Record<string, unknown>)
        : null;
    if (llmPeriod && (!basePeriod || Object.keys(basePeriod).length === 0)) {
        const period = sanitizePeriod(llmPeriod);
        if (period) out.period = period;
    }
    if (filledIssuer) {
        out.source = "llm";
        out.confidence = 0.55;
    }
    return out;
}

function clip(v: unknown): string {
    if (typeof v !== "string") return "";
    return v.replace(/\s+/g, " ").trim().slice(0, FIELD_MAX);
}

function sanitizePeriod(raw: unknown): Record<string, unknown> | null {
    if (!raw || typeof raw !== "object" || Array.isArray(raw)) return null;
    const p = raw as Record<string, unknown>;
    const out: Record<string, unknown> = {};
    const fy = typeof p.fy === "number" ? p.fy : Number(p.fy);
    if (Number.isInteger(fy) && fy >= 1900 && fy <= 2100) out.fy = fy;
    if (typeof p.quarter === "string" && /^Q[1-4]$/i.test(p.quarter.trim())) {
        out.quarter = p.quarter.trim().toUpperCase();
    }
    if (typeof p.date === "string" && p.date.trim()) out.date = p.date.trim().slice(0, 32);
    return Object.keys(out).length > 0 ? out : null;
}

export interface IdentityLlmOpts {
    complete?: (messages: LlmMessage[], opts?: LlmOpts) => Promise<string>;
    enabled?: boolean;
    fastlaneUrl?: string | null;
}

export async function enrichIdentityCard(
    identity: unknown,
    excerpt: string,
    filename: string,
    opts: IdentityLlmOpts = {},
): Promise<Record<string, unknown> | undefined> {
    const base =
        identity && typeof identity === "object" && !Array.isArray(identity)
            ? { ...(identity as Record<string, unknown>) }
            : {};
    const enabled = opts.enabled ?? identityLlmEnabled();
    const fast = opts.fastlaneUrl !== undefined ? opts.fastlaneUrl : fastlaneUrl();
    if (!enabled || !fast || !needsIdentityLlm(base)) {
        return Object.keys(base).length > 0 ? base : undefined;
    }
    const complete = opts.complete ?? llmComplete;
    try {
        const raw = await complete(buildIdentityLlmMessages(excerpt, filename), {
            fast: true,
            json: true,
            maxTokens: MAX_TOKENS,
            timeoutMs: TIMEOUT_MS,
            temperature: 0,
        });
        const parsed = parseIdentityLlm(raw);
        if (!parsed) return base;
        return mergeIdentityCard(base, parsed);
    } catch {
        return base;
    }
}

export function identityExcerptFromChunks(
    chunks: ReadonlyArray<{ primary_content?: unknown; content?: unknown }>,
): string {
    const parts: string[] = [];
    for (const ch of chunks.slice(0, 8)) {
        const t = (
            (typeof ch.primary_content === "string" && ch.primary_content) ||
            (typeof ch.content === "string" && ch.content) ||
            ""
        ).trim();
        if (t) parts.push(t);
        if (parts.join("\n").length >= EXCERPT_MAX) break;
    }
    return parts.join("\n").slice(0, EXCERPT_MAX);
}

export function brainDocumentTitle(filename: string, identity: unknown): string {
    if (!identity || typeof identity !== "object" || Array.isArray(identity)) return filename;
    const o = identity as Record<string, unknown>;
    const issuer = clip(o.issuer);
    const title = clip(o.title_text);
    if (issuer && title && title !== issuer) return `${issuer} — ${title}`.slice(0, FIELD_MAX);
    if (title) return title;
    if (issuer) return issuer;
    return filename;
}

/** Fail-soft wrap: enrich identity on /index args. Default OFF. */
export async function withIdentityIndexArgs(
    args: IndexArgs,
    excerpt: string,
    filename: string,
    opts: IdentityLlmOpts = {},
): Promise<IndexArgs> {
    const identity = await enrichIdentityCard(args.identity, excerpt, filename, opts);
    if (!identity) return args;
    return { ...args, identity, title: brainDocumentTitle(args.title || filename, identity) };
}
