/**
 * Recovery — deterministic fallback when recipe/brain unavailable.
 */

import type { BrainRecipeId } from "./types.ts";

export type BrainRecovery = {
    reason:
        | "no_recipe"
        | "brain_unavailable"
        | "knowledge_missing"
        | "defer_developer"
        | "execution_failed";
    message: string;
    fallback_recipe_id: BrainRecipeId | null;
    actions: Array<"retry" | "ingest_doc" | "clarify" | "use_dev_intelligence">;
};

export function planBrainRecovery(
    kind: BrainRecovery["reason"],
    detail?: string,
): BrainRecovery {
    switch (kind) {
        case "brain_unavailable":
            return {
                reason: kind,
                message:
                    detail ||
                    "GBrain / local-first brain unavailable — enable SHINRAI_BRAIN_URL or SHINRAI_LOCAL_FIRST.",
                fallback_recipe_id: null,
                actions: ["ingest_doc", "retry"],
            };
        case "knowledge_missing":
            return {
                reason: kind,
                message: detail || "Knowledge reference not found.",
                fallback_recipe_id: "brain.search_v1",
                actions: ["clarify", "retry"],
            };
        case "no_recipe":
            return {
                reason: kind,
                message: detail || "Could not select a brain recipe.",
                fallback_recipe_id: "brain.search_v1",
                actions: ["clarify", "retry"],
            };
        case "defer_developer":
            return {
                reason: kind,
                message: detail || "Utterance maps to Developer Intelligence.",
                fallback_recipe_id: null,
                actions: ["use_dev_intelligence"],
            };
        default:
            return {
                reason: "execution_failed",
                message: detail || "Brain recipe failed.",
                fallback_recipe_id: "brain.workspace_context_v1",
                actions: ["retry", "clarify"],
            };
    }
}
