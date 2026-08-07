/**
 * Unified search — federates Core omnisearch facets + intelligence modules.
 * Does not replace GBrain / omnisearch; aggregates presentation hits only.
 */

import type { Product } from "../product.ts";
import { isMeetingIntelligenceEnabled } from "../meetingIntelligence/flag.ts";
import { isFactoryIntelligenceEnabled } from "../factoryIntelligence/flag.ts";
import { isBrainIntelligenceEnabled } from "../brainIntelligence/flag.ts";
import { isDevIntelligenceEnabled } from "../devIntelligence/flag.ts";
import type { UnifiedSearchHit } from "./types.ts";

export async function unifiedPlatformSearch(
    tenant: string,
    product: Product,
    query: string,
    opts: { limit?: number } = {},
): Promise<{ query: string; hits: UnifiedSearchHit[] }> {
    const q = String(query || "").trim();
    const limit = opts.limit ?? 40;
    if (!q) return { query: q, hits: [] };

    const hits: UnifiedSearchHit[] = [];

    // Brain Intelligence (includes GBrain + optional MI/FI facets)
    if (isBrainIntelligenceEnabled()) {
        try {
            const { searchBrainIntelligence } = await import("../brainIntelligence/search.ts");
            const out = await searchBrainIntelligence(tenant, product, q, { limit: Math.min(limit, 20) });
            for (const h of out.hits) {
                hits.push({
                    module: "brain",
                    kind: h.kind,
                    score: h.score,
                    title: String(h.meta?.title || h.document_id || h.kind),
                    snippet: h.snippet,
                    href: h.document_id ? `/corporate/brain?doc=${h.document_id}` : "/corporate/brain",
                    meta: h.meta,
                });
            }
        } catch {
            /* fail-soft */
        }
    }

    // Meeting Intelligence
    if (isMeetingIntelligenceEnabled()) {
        try {
            const { searchMeetingsIntelligence } = await import("../meetingIntelligence/search.ts");
            for (const h of searchMeetingsIntelligence(tenant, product, q, { limit: 8 })) {
                hits.push({
                    module: "meetings",
                    kind: h.kind,
                    score: h.score,
                    title: h.meeting_id,
                    snippet: h.snippet,
                    href: `/corporate/meetings?id=${h.meeting_id}`,
                    meta: { meeting_id: h.meeting_id },
                });
            }
        } catch {
            /* fail-soft */
        }
    }

    // Factory Intelligence
    if (isFactoryIntelligenceEnabled()) {
        try {
            const { searchFactoryIntelligence } = await import("../factoryIntelligence/search.ts");
            for (const h of searchFactoryIntelligence(tenant, product, q, { limit: 8 })) {
                hits.push({
                    module: "factory",
                    kind: h.kind,
                    score: h.score,
                    title: String(h.case_id || h.job_id || h.kind),
                    snippet: h.snippet,
                    href: h.case_id ? `/factory/cases?id=${h.case_id}` : "/factory/cases",
                    meta: { case_id: h.case_id, job_id: h.job_id },
                });
            }
        } catch {
            /* fail-soft */
        }
    }

    // Developer Intelligence (metadata only)
    if (isDevIntelligenceEnabled()) {
        try {
            const { listIntents } = await import("../devIntelligence/intentRegistry.ts");
            const lower = q.toLowerCase();
            for (const intent of listIntents()) {
                const hay = `${intent.intent_id} ${intent.display_name} ${intent.description}`.toLowerCase();
                if (!hay.includes(lower) && !/\b(dev|code|git)\b/i.test(q)) continue;
                hits.push({
                    module: "developer",
                    kind: "intent",
                    score: 2,
                    title: intent.display_name,
                    snippet: intent.description,
                    href: null,
                    meta: { intent_id: intent.intent_id, recipe_id: intent.recipe_id },
                });
            }
        } catch {
            /* fail-soft */
        }
    }

    // Always note Core omnisearch remains available
    hits.push({
        module: "omnisearch",
        kind: "hint",
        score: 0,
        title: "Core Spotlight",
        snippet: "Also available via GET /agent/search (chats · files · knowledge · meetings · calendar · email)",
        href: null,
        meta: { endpoint: "/agent/search" },
    });

    const seen = new Set<string>();
    const uniq: UnifiedSearchHit[] = [];
    for (const h of hits.sort((a, b) => b.score - a.score)) {
        const k = `${h.module}:${h.kind}:${h.title}:${h.snippet.slice(0, 40)}`;
        if (seen.has(k)) continue;
        seen.add(k);
        uniq.push(h);
        if (uniq.length >= limit) break;
    }
    return { query: q, hits: uniq };
}
