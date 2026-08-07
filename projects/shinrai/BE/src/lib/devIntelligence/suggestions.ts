/**
 * History-based suggestions — uses client-supplied history + capability catalogue.
 * No LLM; no WR mutation.
 */

import { listIntents, resolveIntentDef } from "./intentRegistry.ts";
import type { HistoryHint, IntentId, Suggestion, WorkspaceContextInput } from "./types.ts";
import { classifyUtterance } from "./classify.ts";

export function suggestFromHistory(
    context: WorkspaceContextInput = {},
    limit = 8,
): Suggestion[] {
    const recent = Array.isArray(context.recent) ? context.recent : [];
    /** @type {Map<string, Suggestion>} */
    const byKey = new Map<string, Suggestion>();

    for (let i = 0; i < recent.length; i++) {
        const h = recent[i] as HistoryHint;
        const boost = Math.max(1, recent.length - i);
        let intentId = h.intent_id as IntentId | undefined;
        if (!intentId && h.recipe_id) {
            const hit = listIntents().find((d) => d.recipe_id === h.recipe_id);
            intentId = hit?.intent_id;
        }
        if (!intentId && (h.label || h.value)) {
            const c = classifyUtterance(String(h.label || h.value || ""));
            intentId = c.primary?.intent_id;
        }
        if (!intentId) continue;
        const def = resolveIntentDef(intentId);
        if (!def) continue;
        const key = def.intent_id;
        const prev = byKey.get(key);
        const score = (prev?.score || 0) + boost;
        byKey.set(key, {
            intent_id: def.intent_id,
            recipe_id: def.recipe_id,
            tool_ref: def.tool_ref,
            reason: "history",
            score,
            display_name: def.display_name,
        });
    }

    // Seed common developer capabilities when history empty.
    if (byKey.size === 0) {
        for (const id of [
            "intent.dev.explore",
            "intent.dev.search",
            "intent.dev.git_status",
            "intent.dev.build",
            "intent.dev.test",
            "intent.dev.diagnostics",
        ] as IntentId[]) {
            const def = resolveIntentDef(id);
            if (!def) continue;
            byKey.set(id, {
                intent_id: def.intent_id,
                recipe_id: def.recipe_id,
                tool_ref: def.tool_ref,
                reason: "capability",
                score: 1,
                display_name: def.display_name,
            });
        }
    }

    return [...byKey.values()].sort((a, b) => b.score - a.score).slice(0, limit);
}
