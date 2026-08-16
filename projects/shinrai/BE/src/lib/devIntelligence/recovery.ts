/**
 * Recovery — deterministic fallback when classification is ambiguous / low / invalid.
 * Never plans DAGs or invokes models.
 */

import { resolveIntentDef } from "./intentRegistry.ts";
import type { ClassificationResult, IntentId, RecoveryPlan, Suggestion } from "./types.ts";
import { suggestFromHistory } from "./suggestions.ts";
import type { WorkspaceContextInput } from "./types.ts";

export function planRecovery(input: {
    classification: ClassificationResult;
    validationOk: boolean;
    validationErrors?: string[];
    context?: WorkspaceContextInput;
}): { plan: RecoveryPlan; suggestions: Suggestion[]; recoveredIntentId: IntentId | null } {
    const { classification } = input;
    const suggestions = suggestFromHistory(input.context || {}, 6);

    if (!input.validationOk && classification.primary) {
        return {
            plan: {
                reason: "validation_failed",
                actions: ["clarify", "suggest"],
                fallback_intent_id: null,
                message: `Validation failed: ${(input.validationErrors || []).join("; ")}`,
            },
            suggestions,
            recoveredIntentId: null,
        };
    }

    if (!classification.primary) {
        const fallback = "intent.dev.explore" as IntentId;
        return {
            plan: {
                reason: "unknown",
                actions: ["suggest", "fallback_explore", "retry_with_context"],
                fallback_intent_id: fallback,
                message: "No intent matched; fallback to explore or pick a suggestion.",
            },
            suggestions: [
                ...suggestions,
                {
                    intent_id: fallback,
                    recipe_id: resolveIntentDef(fallback)!.recipe_id,
                    tool_ref: resolveIntentDef(fallback)!.tool_ref,
                    reason: "recovery",
                    score: 0,
                    display_name: resolveIntentDef(fallback)!.display_name,
                },
            ],
            recoveredIntentId: fallback,
        };
    }

    if (classification.ambiguous || classification.confidence === "low") {
        const alts = classification.candidates.slice(0, 4).map((c) => {
            const def = resolveIntentDef(c.intent_id)!;
            return {
                intent_id: def.intent_id,
                recipe_id: def.recipe_id,
                tool_ref: def.tool_ref,
                reason: "recovery" as const,
                score: c.score,
                display_name: def.display_name,
            };
        });
        return {
            plan: {
                reason: classification.ambiguous ? "ambiguous" : "low_confidence",
                actions: ["clarify", "suggest"],
                fallback_intent_id: classification.primary.intent_id,
                message: classification.ambiguous
                    ? "Multiple intents scored equally; clarify which action to run."
                    : "Low confidence classification; confirm before execution.",
            },
            suggestions: [...alts, ...suggestions].slice(0, 8),
            recoveredIntentId: classification.primary.intent_id,
        };
    }

    return {
        plan: {
            reason: "unknown",
            actions: ["suggest"],
            fallback_intent_id: null,
            message: "No recovery needed",
        },
        suggestions,
        recoveredIntentId: classification.primary.intent_id,
    };
}
