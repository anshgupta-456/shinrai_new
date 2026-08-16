/**
 * Recovery — deterministic fallback when recipe/job unavailable.
 */

import type { FactoryRecipeId } from "./types.ts";

export type FactoryRecovery = {
    reason: "no_recipe" | "job_missing" | "case_missing" | "defer_developer" | "execution_failed";
    message: string;
    fallback_recipe_id: FactoryRecipeId | null;
    actions: Array<"retry" | "attach_job" | "clarify" | "use_dev_intelligence">;
};

export function planFactoryRecovery(
    kind: FactoryRecovery["reason"],
    detail?: string,
): FactoryRecovery {
    switch (kind) {
        case "job_missing":
            return {
                reason: kind,
                message: detail || "Job snapshot not available — hydrate from Factory Runtime.",
                fallback_recipe_id: null,
                actions: ["attach_job", "retry"],
            };
        case "case_missing":
            return {
                reason: kind,
                message: detail || "Factory case not found.",
                fallback_recipe_id: "factory.search_v1",
                actions: ["clarify", "retry"],
            };
        case "no_recipe":
            return {
                reason: kind,
                message: detail || "Could not select a factory recipe.",
                fallback_recipe_id: "factory.search_v1",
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
                message: detail || "Factory recipe failed.",
                fallback_recipe_id: "factory.review_v1",
                actions: ["retry", "clarify"],
            };
    }
}
